/* Shift the results of common libm functions by one unit in the last place,
   the size of the differences between two correct math libraries. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <math.h>
#define W1(f) double f(double x){ static double(*r)(double); if(!r) r=(double(*)(double))dlsym(RTLD_NEXT,#f); return nextafter(r(x), INFINITY); }
#define W2(f) double f(double x,double y){ static double(*r)(double,double); if(!r) r=(double(*)(double,double))dlsym(RTLD_NEXT,#f); return nextafter(r(x,y), INFINITY); }
W1(sin) W1(cos) W1(tan) W1(asin) W1(acos) W1(atan) W1(exp) W1(log) W2(atan2) W2(pow)
