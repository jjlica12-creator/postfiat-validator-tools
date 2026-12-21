#include <cmath>
#include <cstdio>
#include <algorithm>
#include <cstddef>
int main(){ for(std::size_t unl=1; unl<=60; ++unl) for(std::size_t eff=0; eff<=unl; ++eff){
  std::size_t q = static_cast<std::size_t>(std::max(std::ceil(eff * 0.67f), std::ceil(unl * 0.6f)));
  std::size_t m = static_cast<std::size_t>(std::ceil(unl * 0.25f));
  printf("%zu %zu %zu %zu\n", unl, eff, q, m);} }
