CXX ?= g++
CXXFLAGS ?= -O3 -std=c++17 -march=native -Wall -Wextra
PYTHON ?= python3
libwatch.so: watch.cpp
	$(CXX) $(CXXFLAGS) -fPIC -shared $< -o $@
.PHONY: test bench clean demo
test: libwatch.so
	$(PYTHON) -m unittest -v
bench: libwatch.so
	$(PYTHON) lab.py bench
demo: libwatch.so
	$(PYTHON) lab.py demo
clean:
	rm -f libwatch.so

.PHONY: replay verify
replay: libwatch.so
	$(PYTHON) replay.py
verify: test replay
