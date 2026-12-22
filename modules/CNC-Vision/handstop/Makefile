CXX ?= g++
CXXFLAGS ?= -O3 -std=c++17 -march=native -Wall -Wextra
libhandstop.so: handstop.cpp
	$(CXX) $(CXXFLAGS) -fPIC -shared $< -o $@
.PHONY: test sim clean
test: libhandstop.so
	python3 -m unittest -v test_handstop
sim: libhandstop.so
	python3 sim.py
clean:
	rm -f libhandstop.so
