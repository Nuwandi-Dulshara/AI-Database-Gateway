#include "database.h"

#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include <stdexcept>
#include <vector>

namespace py = pybind11;

namespace {

db_gateway::SqlValue py_to_sql_value(const py::handle& obj) {
    if (obj.is_none()) {
        return std::monostate{};
    }
    if (py::isinstance<py::bool_>(obj)) {
        return static_cast<int64_t>(obj.cast<bool>() ? 1 : 0);
    }
    if (py::isinstance<py::int_>(obj)) {
        return obj.cast<int64_t>();
    }
    if (py::isinstance<py::float_>(obj)) {
        return obj.cast<double>();
    }
    if (py::isinstance<py::str>(obj)) {
        return obj.cast<std::string>();
    }
    throw std::invalid_argument("Unsupported SQL parameter type; expected None, int, float, or str.");
}

py::object sql_value_to_py(const db_gateway::SqlValue& val) {
    return std::visit(
        [](const auto& v) -> py::object {
            using T = std::decay_t<decltype(v)>;
            if constexpr (std::is_same_v<T, std::monostate>) {
                return py::none();
            } else if constexpr (std::is_same_v<T, int64_t>) {
                return py::int_(v);
            } else if constexpr (std::is_same_v<T, double>) {
                return py::float_(v);
            } else if constexpr (std::is_same_v<T, std::string>) {
                return py::str(v);
            }
        },
        val);
}

std::vector<db_gateway::SqlParam> parse_params(const py::object& params_obj) {
    std::vector<db_gateway::SqlParam> out;
    if (params_obj.is_none()) {
        return out;
    }
    if (py::isinstance<py::dict>(params_obj)) {
        for (auto item : params_obj.cast<py::dict>()) {
            db_gateway::SqlParam p;
            p.name = item.first.cast<std::string>();
            p.value = py_to_sql_value(item.second);
            out.push_back(std::move(p));
        }
        return out;
    }
    if (py::isinstance<py::list>(params_obj) || py::isinstance<py::tuple>(params_obj)) {
        for (auto item : params_obj) {
            db_gateway::SqlParam p;
            p.value = py_to_sql_value(item);
            out.push_back(std::move(p));
        }
        return out;
    }
    throw std::invalid_argument("params must be a list, tuple, dict, or None.");
}

}  // namespace

PYBIND11_MODULE(db_gateway, m) {
    m.doc() = "Read-only C++ SQLite gateway powered by pybind11";

    py::class_<db_gateway::DatabaseGateway>(m, "DatabaseGateway")
        .def(py::init<const std::string&, const std::string&, int>(),
             py::arg("db_path"),
             py::arg("approved_dir"),
             py::arg("timeout_ms") = db_gateway::DatabaseGateway::kDefaultTimeoutMs)
        .def("list_tables", &db_gateway::DatabaseGateway::list_tables,
             "List approved user tables in the SQLite database.")
        .def("get_schema",
             [](db_gateway::DatabaseGateway& self, const std::string& table_name) {
                 auto cols = self.get_schema(table_name);
                 py::list result;
                 for (const auto& c : cols) {
                     py::dict d;
                     d["cid"] = c.cid;
                     d["name"] = c.name;
                     d["type"] = c.type;
                     d["notnull"] = c.notnull;
                     d["default_value"] = c.default_value;
                     d["primary_key"] = c.primary_key;
                     d["fk_table"] = c.fk_table;
                     d["fk_column"] = c.fk_column;
                     result.append(std::move(d));
                 }
                 return result;
             },
             py::arg("table_name"),
             "Return columns, types, and key metadata for an approved table.")
        .def("execute_query",
             [](db_gateway::DatabaseGateway& self,
                const std::string& sql,
                const py::object& params,
                int max_rows) {
                 auto parsed = parse_params(params);
                 auto res = self.execute_query(sql, parsed, max_rows);

                 py::list py_rows;
                 for (const auto& row : res.rows) {
                     py::list py_row;
                     for (const auto& cell : row) {
                         py_row.append(sql_value_to_py(cell));
                     }
                     py_rows.append(std::move(py_row));
                 }

                 py::dict out;
                 out["columns"] = res.columns;
                 out["rows"] = std::move(py_rows);
                 out["elapsed_ms"] = res.elapsed_ms;
                 out["truncated"] = res.truncated;
                 return out;
             },
             py::arg("sql"),
             py::arg("params") = py::none(),
             py::arg("max_rows") = db_gateway::DatabaseGateway::kDefaultMaxRows,
             "Execute a bounded read-only parameterized SQL query.")
        .def("get_database_status",
             [](db_gateway::DatabaseGateway& self) {
                 auto st = self.get_database_status();
                 py::dict d;
                 d["connected"] = st.connected;
                 d["database_path"] = st.database_path;
                 d["approved_dir"] = st.approved_dir;
                 d["sqlite_version"] = st.sqlite_version;
                 d["table_count"] = st.table_count;
                 d["error"] = st.error;
                 return d;
             },
             "Return database connection status.");
}

