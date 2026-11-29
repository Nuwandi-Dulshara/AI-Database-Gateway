#pragma once

#include <sqlite3.h>

#include <chrono>
#include <filesystem>
#include <memory>
#include <optional>
#include <set>
#include <string>
#include <variant>
#include <vector>

namespace db_gateway {

using SqlValue = std::variant<std::monostate, int64_t, double, std::string>;

struct SqlParam {
    std::optional<std::string> name;  // empty for positional
    SqlValue value;
};

struct ColumnInfo {
    int cid = 0;
    std::string name;
    std::string type;
    bool notnull = false;
    std::string default_value;
    bool primary_key = false;
    std::string fk_table;
    std::string fk_column;
};

struct QueryResult {
    std::vector<std::string> columns;
    std::vector<std::vector<SqlValue>> rows;
    double elapsed_ms = 0.0;
    bool truncated = false;
};

struct DatabaseStatus {
    bool connected = false;
    std::string database_path;
    std::string approved_dir;
    std::string sqlite_version;
    int table_count = 0;
    std::string error;
};

struct AuthorizerContext {
    std::set<std::string> approved_tables;
    bool allow_internal_metadata = false;
};

class SqliteConnectionGuard {
public:
    SqliteConnectionGuard() = default;
    explicit SqliteConnectionGuard(sqlite3* db) : db_(db) {}
    ~SqliteConnectionGuard();

    SqliteConnectionGuard(const SqliteConnectionGuard&) = delete;
    SqliteConnectionGuard& operator=(const SqliteConnectionGuard&) = delete;
    SqliteConnectionGuard(SqliteConnectionGuard&& other) noexcept;
    SqliteConnectionGuard& operator=(SqliteConnectionGuard&& other) noexcept;

    sqlite3* get() const { return db_; }
    void reset(sqlite3* db = nullptr);
    explicit operator bool() const { return db_ != nullptr; }

private:
    sqlite3* db_ = nullptr;
};

class SqliteStmtGuard {
public:
    SqliteStmtGuard() = default;
    explicit SqliteStmtGuard(sqlite3_stmt* stmt) : stmt_(stmt) {}
    ~SqliteStmtGuard();

    SqliteStmtGuard(const SqliteStmtGuard&) = delete;
    SqliteStmtGuard& operator=(const SqliteStmtGuard&) = delete;
    SqliteStmtGuard(SqliteStmtGuard&& other) noexcept;
    SqliteStmtGuard& operator=(SqliteStmtGuard&& other) noexcept;

    sqlite3_stmt* get() const { return stmt_; }
    sqlite3_stmt** ptr() { return &stmt_; }
    void reset(sqlite3_stmt* stmt = nullptr);

private:
    sqlite3_stmt* stmt_ = nullptr;
};

class DatabaseGateway {
public:
    static constexpr int kDefaultMaxRows = 500;
    static constexpr int kHardMaxRows = 1000;
    static constexpr int kDefaultTimeoutMs = 5000;

    DatabaseGateway(const std::string& db_path,
                    const std::string& approved_dir,
                    int timeout_ms = kDefaultTimeoutMs);

    ~DatabaseGateway() = default;

    std::vector<std::string> list_tables();
    std::vector<ColumnInfo> get_schema(const std::string& table_name);
    QueryResult execute_query(const std::string& sql,
                              const std::vector<SqlParam>& params = {},
                              int max_rows = kDefaultMaxRows);
    DatabaseStatus get_database_status();

private:
    void open_readonly();
    void discover_approved_tables();
    static bool is_path_within_dir(const std::filesystem::path& target,
                                    const std::filesystem::path& base_dir);
    static int authorizer_callback(void* user_data,
                                   int action_code,
                                   const char* arg1,
                                   const char* arg2,
                                   const char* db_name,
                                   const char* trigger_or_view);
    static int progress_callback(void* user_data);

    std::filesystem::path db_path_;
    std::filesystem::path approved_dir_;
    int timeout_ms_;
    SqliteConnectionGuard db_;
    AuthorizerContext auth_ctx_;
};

}  // namespace db_gateway

