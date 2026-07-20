// pybind11 bindings for the matching engine (lob::OrderBook), so tick data
// pulled from kdb+ can be replayed through the C++ book from Python.
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include "lob/order_book.hpp"

namespace py = pybind11;
using Book = lob::OrderBook<lob::PoolAllocator>;

PYBIND11_MODULE(kdb_bridge, m) {
    m.doc() = "C++ matching engine bridge for KDB+/q tick replay";

    py::enum_<lob::Side>(m, "Side")
        .value("Buy", lob::Side::Buy)
        .value("Sell", lob::Side::Sell);

    py::class_<lob::Trade>(m, "Trade")
        .def_readonly("taker_id", &lob::Trade::taker_id)
        .def_readonly("maker_id", &lob::Trade::maker_id)
        .def_readonly("price", &lob::Trade::price)
        .def_readonly("qty", &lob::Trade::qty)
        .def("__repr__", [](const lob::Trade& t) {
            return "Trade(price=" + std::to_string(t.price) +
                   ", qty=" + std::to_string(t.qty) + ")";
        });

    py::class_<Book>(m, "OrderBook")
        .def(py::init<lob::Price, lob::Price, std::size_t, std::size_t>(),
             py::arg("min_price"), py::arg("max_price"),
             py::arg("expected_total_orders") = 1 << 20,
             py::arg("expected_open_orders") = 1 << 20)
        .def("add_limit", &Book::add_limit,
             py::arg("side"), py::arg("price"), py::arg("qty"))
        .def("add_market", &Book::add_market, py::arg("side"), py::arg("qty"))
        .def("cancel", &Book::cancel, py::arg("order_id"))
        .def("modify", &Book::modify,
             py::arg("order_id"), py::arg("new_price"), py::arg("new_qty"))
        .def("best_bid", &Book::best_bid)
        .def("best_ask", &Book::best_ask)
        .def("qty_at", &Book::qty_at, py::arg("side"), py::arg("price"))
        .def("open_orders", &Book::open_orders)
        .def("trades", &Book::trades, py::return_value_policy::reference_internal)
        .def("clear_trades", &Book::clear_trades);
}
