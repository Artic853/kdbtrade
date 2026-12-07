cmake_minimum_required(VERSION 3.16)
project(kdb_bridge)

set(CMAKE_CXX_STANDARD 20)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# pip install pybind11, then from this directory:
#   cmake -S . -B build -Dpybind11_DIR=$(python -m pybind11 --cmakedir)
#   cmake --build build --config Release
find_package(pybind11 REQUIRED)

# The matching engine is header-only (sibling repo of kdbtrade).
set(MATCHING_ENGINE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/../../../-matching-engine"
    CACHE PATH "Path to the matching engine checkout")
if(NOT EXISTS "${MATCHING_ENGINE_DIR}/include/lob/order_book.hpp")
  message(FATAL_ERROR "Provide -DMATCHING_ENGINE_DIR=/path/to/-matching-engine")
endif()

pybind11_add_module(kdb_bridge bridge.cpp)
target_include_directories(kdb_bridge PRIVATE "${MATCHING_ENGINE_DIR}/include")
