cmake_minimum_required(VERSION 3.16)
project(db_gateway LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)
set(CMAKE_CXX_EXTENSIONS OFF)

find_package(Python COMPONENTS Interpreter Development.Module REQUIRED)
find_package(pybind11 CONFIG REQUIRED)
find_package(SQLite3 REQUIRED)

pybind11_add_module(db_gateway
    database.cpp
    bindings.cpp
)

target_link_libraries(db_gateway PRIVATE SQLite::SQLite3)

if(MSVC)
    target_compile_options(db_gateway PRIVATE /W4 /EHsc)
else()
    target_compile_options(db_gateway PRIVATE -Wall -Wextra -Wpedantic)
endif()

