#include "database.h"

#include <algorithm>
#include <cctype>
#include <stdexcept>
#include <unordered_set>

namespace db_gateway {

namespace {

struct ProgressContext {
    std::chrono::steady_clock::time_point deadline;
    bool timed_out = false;
};

struct InternalMetadataScope {
    AuthorizerContext& ctx;
    bool prev;
    explicit InternalMetadataScope(AuthorizerContext& c)
        : ctx(c), prev(c.allow_internal_metadata) {
        ctx.allow_internal_metadata = true;
    }
    ~InternalMetadataScope() { ctx.allow_internal_metadata = prev; }
};

std::string to_lower(std::string s) {
    std::transform(s.begin(), s.end(), s.begin(),
                   [](unsigned char c) { return static_cast<char>(std::tolower(c)); });
    return s;
}

bool is_whitespace_only(const char* s) {
    if (!s) return true;
    while (*s != '\0') {
        if (!std::isspace(static_cast<unsigned char>(*s))) {
            return false;
        }
        ++s;
    }
    return true;
}

const std::unordered_set<std::string>& allowed_sql_functions() {
    static const std::unordered_set<std::string> kAllowed = {
        "abs", "avg", "char", "coalesce", "count", "date", "datetime",
        "dense_rank", "first_value", "glob", "group_concat", "hex",
        "ifnull", "iif", "instr", "json", "json_array", "json_extract",
        "json_object", "json_type", "julianday", "lag", "last_value",
        "lead", "length", "like", "lower", "ltrim", "max", "min",
        "nullif", "printf", "quote", "rank", "replace", "round",
        "row_number", "rtrim", "sqlite_version", "strftime", "substr",
        "substring", "sum", "time", "total", "trim", "typeof", "unicode",
        "unixepoch", "upper"
    };
    return kAllowed;
}

}  // namespace

SqliteConnectionGuard::~SqliteConnectionGuard() {
    reset();
}

SqliteConnectionGuard::SqliteConnectionGuard(SqliteConnectionGuard&& other) noexcept
    : db_(other.db_) {
    other.db_ = nullptr;
}

SqliteConnectionGuard& SqliteConnectionGuard::operator=(SqliteConnectionGuard&& other) noexcept {
    if (this != &other) {
        reset(other.db_);
        other.db_ = nullptr;
    }
    return *this;
}

void SqliteConnectionGuard::reset(sqlite3* db) {
    if (db_) {
        sqlite3_close_v2(db_);
    }
    db_ = db;
}

SqliteStmtGuard::~SqliteStmtGuard() {
    reset();
}

SqliteStmtGuard::SqliteStmtGuard(SqliteStmtGuard&& other) noexcept
    : stmt_(other.stmt_) {
    other.stmt_ = nullptr;
}

SqliteStmtGuard& SqliteStmtGuard::operator=(SqliteStmtGuard&& other) noexcept {
    if (this != &other) {
        reset(other.stmt_);
        other.stmt_ = nullptr;
    }
    return *this;
}

void SqliteStmtGuard::reset(sqlite3_stmt* stmt) {
    if (stmt_) {
        sqlite3_finalize(stmt_);
    }
    stmt_ = stmt;
}

bool DatabaseGateway::is_path_within_dir(const std::filesystem::path& target,
                                          const std::filesystem::path& base_dir) {
    auto rel = target.lexically_relative(base_dir);
    if (rel.empty()) {
        return false;
    }
    for (const auto& part : rel) {
        if (part == "..") {
            return false;
        }
    }
    return true;
}

DatabaseGateway::DatabaseGateway(const std::string& db_path,
                                 const std::string& approved_dir,
                                 int timeout_ms)
    : timeout_ms_(timeout_ms > 0 ? timeout_ms : kDefaultTimeoutMs) {
    std::error_code ec;
    approved_dir_ = std::filesystem::weakly_canonical(std::filesystem::path(approved_dir), ec);
    if (ec || !std::filesystem::exists(approved_dir_, ec) ||
        !std::filesystem::is_directory(approved_dir_, ec)) {
        throw std::runtime_error("Approved database directory does not exist: " + approved_dir);
    }

    db_path_ = std::filesystem::weakly_canonical(std::filesystem::path(db_path), ec);
    if (ec || !is_path_within_dir(db_path_, approved_dir_)) {
        throw std::runtime_error("Database path is outside the approved directory.");
    }
    if (!std::filesystem::exists(db_path_, ec) ||
        !std::filesystem::is_regular_file(db_path_, ec)) {
        throw std::runtime_error("Database file does not exist: " + db_path_.string());
    }

    open_readonly();
}

void DatabaseGateway::open_readonly() {
    sqlite3* raw_db = nullptr;
    int rc = sqlite3_open_v2(db_path_.string().c_str(), &raw_db, SQLITE_OPEN_READONLY, nullptr);
    SqliteConnectionGuard guard(raw_db);
    if (rc != SQLITE_OK) {
        std::string msg = raw_db ? sqlite3_errmsg(raw_db) : "Failed to open SQLite database";
        throw std::runtime_error("SQLite open error: " + msg);
    }
    db_ = std::move(guard);

    // Disable extension loading explicitly
    sqlite3_db_config(db_.get(), SQLITE_DBCONFIG_ENABLE_LOAD_EXTENSION, 0, nullptr);

    // Enforce read-only mode at the SQLite engine level
    char* err_msg = nullptr;
    rc = sqlite3_exec(db_.get(), "PRAGMA query_only = ON;", nullptr, nullptr, &err_msg);
    if (rc != SQLITE_OK) {
        std::string msg = err_msg ? err_msg : "Failed to enable PRAGMA query_only";
        if (err_msg) sqlite3_free(err_msg);
        throw std::runtime_error(msg);
    }

    // Discover approved user tables before locking down authorizer
    discover_approved_tables();

    // Install strict authorizer
    rc = sqlite3_set_authorizer(db_.get(), &DatabaseGateway::authorizer_callback, &auth_ctx_);
    if (rc != SQLITE_OK) {
        throw std::runtime_error("Failed to install SQLite authorizer");
    }
}

void DatabaseGateway::discover_approved_tables() {
    auth_ctx_.approved_tables.clear();
    SqliteStmtGuard stmt;
    const char* sql =
        "SELECT name FROM sqlite_master "
        "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name;";
    int rc = sqlite3_prepare_v2(db_.get(), sql, -1, stmt.ptr(), nullptr);
    if (rc != SQLITE_OK) {
        throw std::runtime_error(std::string("Failed to list tables: ") + sqlite3_errmsg(db_.get()));
    }
    while ((rc = sqlite3_step(stmt.get())) == SQLITE_ROW) {
        const unsigned char* text = sqlite3_column_text(stmt.get(), 0);
        if (text) {
            auth_ctx_.approved_tables.insert(to_lower(reinterpret_cast<const char*>(text)));
        }
    }
    if (rc != SQLITE_DONE) {
        throw std::runtime_error(std::string("Error iterating tables: ") + sqlite3_errmsg(db_.get()));
    }
}

int DatabaseGateway::authorizer_callback(void* user_data,
                                         int action_code,
                                         const char* arg1,
                                         const char* arg2,
                                         const char* /*db_name*/,
                                         const char* /*trigger_or_view*/) {
    auto* ctx = static_cast<AuthorizerContext*>(user_data);

    switch (action_code) {
        case SQLITE_SELECT:
            return SQLITE_OK;

        case SQLITE_READ: {
            if (!arg1) return SQLITE_DENY;
            std::string table = to_lower(arg1);
            if (ctx->allow_internal_metadata &&
                (table == "sqlite_master" || table == "sqlite_schema")) {
                return SQLITE_OK;
            }
            if (ctx->approved_tables.count(table) > 0) {
                return SQLITE_OK;
            }
            return SQLITE_DENY;
        }

        case SQLITE_FUNCTION: {
            if (!arg2) return SQLITE_DENY;
            std::string fn = to_lower(arg2);
            if (allowed_sql_functions().count(fn) > 0) {
                return SQLITE_OK;
            }
            return SQLITE_DENY;
        }

        case SQLITE_PRAGMA: {
            if (ctx->allow_internal_metadata && arg1) {
                std::string pragma_name = to_lower(arg1);
                if (pragma_name == "table_info" || pragma_name == "foreign_key_list") {
                    return SQLITE_OK;
                }
            }
            return SQLITE_DENY;
        }

        default:
            // Denies INSERT, UPDATE, DELETE, CREATE_*, DROP_*, ALTER_TABLE,
            // ATTACH, DETACH, REINDEX, TRANSACTION, etc.
            return SQLITE_DENY;
    }
}

int DatabaseGateway::progress_callback(void* user_data) {
    auto* ctx = static_cast<ProgressContext*>(user_data);
    if (std::chrono::steady_clock::now() >= ctx->deadline) {
        ctx->timed_out = true;
        return 1;  // interrupt query
    }
    return 0;
}

std::vector<std::string> DatabaseGateway::list_tables() {
    InternalMetadataScope scope(auth_ctx_);
    std::vector<std::string> tables;
    SqliteStmtGuard stmt;
    const char* sql =
        "SELECT name FROM sqlite_master "
        "WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' "
        "ORDER BY name;";
    int rc = sqlite3_prepare_v2(db_.get(), sql, -1, stmt.ptr(), nullptr);
    if (rc != SQLITE_OK) {
        throw std::runtime_error(std::string("Failed to list tables: ") + sqlite3_errmsg(db_.get()));
    }
    while ((rc = sqlite3_step(stmt.get())) == SQLITE_ROW) {
        const unsigned char* text = sqlite3_column_text(stmt.get(), 0);
        if (text) {
            tables.emplace_back(reinterpret_cast<const char*>(text));
        }
    }
    if (rc != SQLITE_DONE) {
        throw std::runtime_error(std::string("Error reading tables: ") + sqlite3_errmsg(db_.get()));
    }
    return tables;
}

std::vector<ColumnInfo> DatabaseGateway::get_schema(const std::string& table_name) {
    std::string lower_name = to_lower(table_name);
    if (auth_ctx_.approved_tables.count(lower_name) == 0) {
        throw std::invalid_argument("Table is not in the approved table list: " + table_name);
    }

    InternalMetadataScope scope(auth_ctx_);
    std::vector<ColumnInfo> cols;

    // Safe because table_name was validated against auth_ctx_.approved_tables
    std::string pragma_sql = "PRAGMA table_info(\"" + table_name + "\");";
    SqliteStmtGuard stmt;
    int rc = sqlite3_prepare_v2(db_.get(), pragma_sql.c_str(), -1, stmt.ptr(), nullptr);
    if (rc != SQLITE_OK) {
        throw std::runtime_error(std::string("Failed to inspect schema: ") + sqlite3_errmsg(db_.get()));
    }

    while ((rc = sqlite3_step(stmt.get())) == SQLITE_ROW) {
        ColumnInfo col;
        col.cid = sqlite3_column_int(stmt.get(), 0);
        const unsigned char* cname = sqlite3_column_text(stmt.get(), 1);
        const unsigned char* ctype = sqlite3_column_text(stmt.get(), 2);
        col.name = cname ? reinterpret_cast<const char*>(cname) : "";
        col.type = ctype ? reinterpret_cast<const char*>(ctype) : "";
        col.notnull = sqlite3_column_int(stmt.get(), 3) != 0;
        const unsigned char* dflt = sqlite3_column_text(stmt.get(), 4);
        col.default_value = dflt ? reinterpret_cast<const char*>(dflt) : "";
        col.primary_key = sqlite3_column_int(stmt.get(), 5) > 0;
        cols.push_back(std::move(col));
    }
    if (rc != SQLITE_DONE) {
        throw std::runtime_error(std::string("Error reading table_info: ") + sqlite3_errmsg(db_.get()));
    }

    // Fetch foreign key info
    std::string fk_sql = "PRAGMA foreign_key_list(\"" + table_name + "\");";
    SqliteStmtGuard fk_stmt;
    rc = sqlite3_prepare_v2(db_.get(), fk_sql.c_str(), -1, fk_stmt.ptr(), nullptr);
    if (rc == SQLITE_OK) {
        while (sqlite3_step(fk_stmt.get()) == SQLITE_ROW) {
            const unsigned char* ref_table = sqlite3_column_text(fk_stmt.get(), 2);
            const unsigned char* from_col = sqlite3_column_text(fk_stmt.get(), 3);
            const unsigned char* to_col = sqlite3_column_text(fk_stmt.get(), 4);
            if (from_col && ref_table && to_col) {
                std::string from_str(reinterpret_cast<const char*>(from_col));
                for (auto& col : cols) {
                    if (col.name == from_str) {
                        col.fk_table = reinterpret_cast<const char*>(ref_table);
                        col.fk_column = reinterpret_cast<const char*>(to_col);
                    }
                }
            }
        }
    }

    return cols;
}

QueryResult DatabaseGateway::execute_query(const std::string& sql,
                                           const std::vector<SqlParam>& params,
                                           int max_rows) {
    if (is_whitespace_only(sql.c_str())) {
        throw std::invalid_argument("SQL query cannot be empty.");
    }

    int effective_max = max_rows <= 0 ? kDefaultMaxRows : std::min(max_rows, kHardMaxRows);

    const char* tail = nullptr;
    SqliteStmtGuard stmt;
    int rc = sqlite3_prepare_v2(db_.get(), sql.c_str(), static_cast<int>(sql.size()),
                                stmt.ptr(), &tail);
    if (rc != SQLITE_OK) {
        throw std::runtime_error(std::string("SQL error: ") + sqlite3_errmsg(db_.get()));
    }
    if (!stmt.get()) {
        throw std::invalid_argument("No executable SQL statement found.");
    }

    // Reject multiple statements (allow trailing whitespace and optional single semicolon)
    if (tail && !is_whitespace_only(tail)) {
        const char* p = tail;
        while (*p && std::isspace(static_cast<unsigned char>(*p))) {
            ++p;
        }
        if (*p == ';') {
            ++p;
        }
        if (!is_whitespace_only(p)) {
            throw std::invalid_argument("Multiple SQL statements are not allowed.");
        }
    }

    // Verify read-only statement
    if (sqlite3_stmt_readonly(stmt.get()) == 0) {
        throw std::runtime_error("Only read-only SQL statements are allowed.");
    }

    // Bind parameters
    int positional_idx = 1;
    for (const auto& param : params) {
        int bind_idx = 0;
        if (param.name.has_value()) {
            std::string param_name = *param.name;
            if (!param_name.empty() && param_name[0] != ':' &&
                param_name[0] != '@' && param_name[0] != '$') {
                param_name = ":" + param_name;
            }
            bind_idx = sqlite3_bind_parameter_index(stmt.get(), param_name.c_str());
            if (bind_idx == 0) {
                throw std::invalid_argument("Unknown SQL parameter: " + *param.name);
            }
        } else {
            bind_idx = positional_idx++;
        }

        int bind_rc = SQLITE_OK;
        std::visit(
            [&](const auto& val) {
                using T = std::decay_t<decltype(val)>;
                if constexpr (std::is_same_v<T, std::monostate>) {
                    bind_rc = sqlite3_bind_null(stmt.get(), bind_idx);
                } else if constexpr (std::is_same_v<T, int64_t>) {
                    bind_rc = sqlite3_bind_int64(stmt.get(), bind_idx, val);
                } else if constexpr (std::is_same_v<T, double>) {
                    bind_rc = sqlite3_bind_double(stmt.get(), bind_idx, val);
                } else if constexpr (std::is_same_v<T, std::string>) {
                    bind_rc = sqlite3_bind_text(stmt.get(), bind_idx, val.c_str(),
                                                static_cast<int>(val.size()), SQLITE_TRANSIENT);
                }
            },
            param.value);

        if (bind_rc != SQLITE_OK) {
            throw std::runtime_error(std::string("Parameter bind error: ") +
                                     sqlite3_errmsg(db_.get()));
        }
    }

    // Set up execution deadline via progress handler
    ProgressContext prog_ctx{
        std::chrono::steady_clock::now() + std::chrono::milliseconds(timeout_ms_),
        false
    };
    sqlite3_progress_handler(db_.get(), 1000, &DatabaseGateway::progress_callback, &prog_ctx);

    struct ProgressCleanup {
        sqlite3* db;
        ~ProgressCleanup() { sqlite3_progress_handler(db, 0, nullptr, nullptr); }
    } prog_cleanup{db_.get()};

    auto start_time = std::chrono::steady_clock::now();

    QueryResult result;
    int col_count = sqlite3_column_count(stmt.get());
    result.columns.reserve(col_count);
    for (int i = 0; i < col_count; ++i) {
        const char* col_name = sqlite3_column_name(stmt.get(), i);
        result.columns.emplace_back(col_name ? col_name : "");
    }

    while ((rc = sqlite3_step(stmt.get())) == SQLITE_ROW) {
        if (static_cast<int>(result.rows.size()) >= effective_max) {
            result.truncated = true;
            break;
        }
        std::vector<SqlValue> row;
        row.reserve(col_count);
        for (int i = 0; i < col_count; ++i) {
            int col_type = sqlite3_column_type(stmt.get(), i);
            switch (col_type) {
                case SQLITE_NULL:
                    row.emplace_back(std::monostate{});
                    break;
                case SQLITE_INTEGER:
                    row.emplace_back(static_cast<int64_t>(sqlite3_column_int64(stmt.get(), i)));
                    break;
                case SQLITE_FLOAT:
                    row.emplace_back(sqlite3_column_double(stmt.get(), i));
                    break;
                case SQLITE_TEXT: {
                    const unsigned char* txt = sqlite3_column_text(stmt.get(), i);
                    int bytes = sqlite3_column_bytes(stmt.get(), i);
                    row.emplace_back(
                        txt ? std::string(reinterpret_cast<const char*>(txt), bytes)
                            : std::string{});
                    break;
                }
                case SQLITE_BLOB: {
                    const void* blob = sqlite3_column_blob(stmt.get(), i);
                    int bytes = sqlite3_column_bytes(stmt.get(), i);
                    row.emplace_back(
                        blob ? std::string(static_cast<const char*>(blob), bytes)
                             : std::string{});
                    break;
                }
                default:
                    row.emplace_back(std::monostate{});
                    break;
            }
        }
        result.rows.push_back(std::move(row));
    }

    auto end_time = std::chrono::steady_clock::now();
    result.elapsed_ms =
        std::chrono::duration<double, std::milli>(end_time - start_time).count();

    if (prog_ctx.timed_out || rc == SQLITE_INTERRUPT) {
        throw std::runtime_error("Query execution exceeded the 5-second deadline.");
    }
    if (rc != SQLITE_DONE && !result.truncated) {
        throw std::runtime_error(std::string("Query execution error: ") +
                                 sqlite3_errmsg(db_.get()));
    }

    return result;
}

DatabaseStatus DatabaseGateway::get_database_status() {
    DatabaseStatus status;
    status.connected = static_cast<bool>(db_);
    status.database_path = db_path_.string();
    status.approved_dir = approved_dir_.string();
    status.sqlite_version = sqlite3_libversion();
    status.table_count = static_cast<int>(auth_ctx_.approved_tables.size());
    return status;
}

}  // namespace db_gateway

