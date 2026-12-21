# 표시용 LaTeX 스냅숏 (SymPy vs Haskell)

`python -m bench.latex_snapshot`로 만든다.
값은 `tests/test_symbolic_parity.py`가 검사한다.

## two-level

Z = $1 + e^{-\beta \epsilon}$

- $F$
  - SymPy: $- \frac{\log{\left(1 + e^{- \beta \epsilon} \right)}}{\beta}$
  - Haskell: $- \frac{\log{\left(e^{- \beta \epsilon} + 1 \right)}}{\beta}$
- $U$
  - SymPy: $\frac{\epsilon}{e^{\beta \epsilon} + 1}$
  - Haskell: $\frac{\epsilon}{e^{\beta \epsilon} + 1}$
- $S$
  - SymPy: $\frac{\beta \epsilon}{e^{\beta \epsilon} + 1} + \log{\left(1 + e^{- \beta \epsilon} \right)}$
  - Haskell: $\frac{\beta \epsilon}{e^{\beta \epsilon} + 1} + \log{\left(e^{- \beta \epsilon} + 1 \right)}$
- $C_V$
  - SymPy: $\frac{\beta^{2} \epsilon^{2}}{4 \cosh^{2}{\left(\frac{\beta \epsilon}{2} \right)}}$
  - Haskell: $\frac{\beta^{2} \epsilon^{2} e^{\beta \epsilon}}{\left(e^{\beta \epsilon} + 1\right)^{2}}$

## quantum-oscillator

Z = $\frac{1}{2\sinh(\beta\hbar\omega/2)}$

- $F$
  - SymPy: $\frac{\log{\left(2 \sinh{\left(\frac{\beta \hbar \omega}{2} \right)} \right)}}{\beta}$
  - Haskell: $\frac{\log{\left(2 \sinh{\left(\frac{\beta \hbar \omega}{2} \right)} \right)}}{\beta}$
- $U$
  - SymPy: $\frac{\hbar \omega}{2 \tanh{\left(\frac{\beta \hbar \omega}{2} \right)}}$
  - Haskell: $\frac{\hbar \omega}{2 \tanh{\left(\frac{\beta \hbar \omega}{2} \right)}}$
- $S$
  - SymPy: $\frac{\beta \hbar \omega}{2 \tanh{\left(\frac{\beta \hbar \omega}{2} \right)}} - \log{\left(2 \sinh{\left(\frac{\beta \hbar \omega}{2} \right)} \right)}$
  - Haskell: $\frac{\beta \hbar \omega}{2 \tanh{\left(\frac{\beta \hbar \omega}{2} \right)}} - \log{\left(2 \sinh{\left(\frac{\beta \hbar \omega}{2} \right)} \right)}$
- $C_V$
  - SymPy: $\frac{\beta^{2} \hbar^{2} \omega^{2}}{2 \left(\cosh{\left(\beta \hbar \omega \right)} - 1\right)}$
  - Haskell: $\frac{\beta^{2} \hbar^{2} \omega^{2}}{4 \sinh^{2}{\left(\frac{\beta \hbar \omega}{2} \right)}}$

## ideal-gas

Z = $\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}$

- $F$
  - SymPy: $- \frac{\log{\left(\frac{V^{N} h^{- 3 N} m^{\frac{3 N}{2}} \left(\frac{2 \pi}{\beta}\right)^{\frac{3 N}{2}}}{\Gamma\left(N + 1\right)} \right)}}{\beta}$
  - Haskell: $- \frac{N \log{\left(V \right)} + \frac{3 N \log{\left(\frac{2 \pi m}{\beta h^{2}} \right)}}{2} - \log{\left(\Gamma\left(N + 1\right) \right)}}{\beta}$
- $U$
  - SymPy: $\frac{3 N}{2 \beta}$
  - Haskell: $\frac{3 N}{2 \beta}$
- $S$
  - SymPy: $\frac{3 N}{2} + \log{\left(\frac{V^{N} h^{- 3 N} m^{\frac{3 N}{2}} \left(\frac{2 \pi}{\beta}\right)^{\frac{3 N}{2}}}{\Gamma\left(N + 1\right)} \right)}$
  - Haskell: $\frac{3 N}{2} + N \log{\left(V \right)} + \frac{3 N \log{\left(\frac{2 \pi m}{\beta h^{2}} \right)}}{2} - \log{\left(\Gamma\left(N + 1\right) \right)}$
- $C_V$
  - SymPy: $\frac{3 N}{2}$
  - Haskell: $\frac{3 N}{2}$

## paramagnet

Z = $(2\cosh(\beta\mu B))^N$

- $F$
  - SymPy: $- \frac{N \log{\left(2 \cosh{\left(B \beta \mu \right)} \right)}}{\beta}$
  - Haskell: $- \frac{N \log{\left(2 \cosh{\left(B \beta \mu \right)} \right)}}{\beta}$
- $U$
  - SymPy: $- B N \mu \tanh{\left(B \beta \mu \right)}$
  - Haskell: $- B N \mu \tanh{\left(B \beta \mu \right)}$
- $S$
  - SymPy: $- B N \beta \mu \tanh{\left(B \beta \mu \right)} + N \log{\left(2 \cosh{\left(B \beta \mu \right)} \right)}$
  - Haskell: $N \log{\left(2 \cosh{\left(B \beta \mu \right)} \right)} - B N \beta \mu \tanh{\left(B \beta \mu \right)}$
- $C_V$
  - SymPy: $\frac{B^{2} N \beta^{2} \mu^{2}}{\cosh^{2}{\left(B \beta \mu \right)}}$
  - Haskell: $\frac{B^{2} N \beta^{2} \mu^{2}}{\cosh^{2}{\left(B \beta \mu \right)}}$

## einstein-solid

Z = $\left(\frac{1}{2\sinh(\beta\epsilon/2)}\right)^{3N}$

- $F$
  - SymPy: $\frac{3 N \log{\left(2 \sinh{\left(\frac{\beta \epsilon}{2} \right)} \right)}}{\beta}$
  - Haskell: $\frac{3 N \log{\left(2 \sinh{\left(\frac{\beta \epsilon}{2} \right)} \right)}}{\beta}$
- $U$
  - SymPy: $\frac{3 N \epsilon}{2 \tanh{\left(\frac{\beta \epsilon}{2} \right)}}$
  - Haskell: $\frac{3 N \epsilon}{2 \tanh{\left(\frac{\beta \epsilon}{2} \right)}}$
- $S$
  - SymPy: $\frac{3 N \beta \epsilon}{2 \tanh{\left(\frac{\beta \epsilon}{2} \right)}} - 3 N \log{\left(2 \sinh{\left(\frac{\beta \epsilon}{2} \right)} \right)}$
  - Haskell: $\frac{3 N \beta \epsilon}{2 \tanh{\left(\frac{\beta \epsilon}{2} \right)}} - 3 N \log{\left(2 \sinh{\left(\frac{\beta \epsilon}{2} \right)} \right)}$
- $C_V$
  - SymPy: $\frac{3 N \beta^{2} \epsilon^{2}}{2 \left(\cosh{\left(\beta \epsilon \right)} - 1\right)}$
  - Haskell: $\frac{3 N \beta^{2} \epsilon^{2}}{4 \sinh^{2}{\left(\frac{\beta \epsilon}{2} \right)}}$

## ising-ring

Z = $(2\cosh(\beta J))^N + (2\sinh(\beta J))^N$

- $F$
  - SymPy: $- \frac{\log{\left(2^{N} \sinh^{N}{\left(J \beta \right)} + 2^{N} \cosh^{N}{\left(J \beta \right)} \right)}}{\beta}$
  - Haskell: $- \frac{\log{\left(\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N} \right)}}{\beta}$
- $U$
  - SymPy: $- \frac{J N \left(\sinh^{2}{\left(J \beta \right)} \cosh^{N}{\left(J \beta \right)} + \sinh^{N}{\left(J \beta \right)} \cosh^{2}{\left(J \beta \right)}\right)}{\left(\sinh^{N}{\left(J \beta \right)} + \cosh^{N}{\left(J \beta \right)}\right) \sinh{\left(J \beta \right)} \cosh{\left(J \beta \right)}}$
  - Haskell: $- \frac{2 J N \sinh{\left(J \beta \right)} \left(2 \cosh{\left(J \beta \right)}\right)^{N - 1} + 2 J N \cosh{\left(J \beta \right)} \left(2 \sinh{\left(J \beta \right)}\right)^{N - 1}}{\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N}}$
- $S$
  - SymPy: $- \frac{J N \beta \left(\sinh^{2}{\left(J \beta \right)} \cosh^{N}{\left(J \beta \right)} + \sinh^{N}{\left(J \beta \right)} \cosh^{2}{\left(J \beta \right)}\right)}{\left(\sinh^{N}{\left(J \beta \right)} + \cosh^{N}{\left(J \beta \right)}\right) \sinh{\left(J \beta \right)} \cosh{\left(J \beta \right)}} + \log{\left(2^{N} \sinh^{N}{\left(J \beta \right)} + 2^{N} \cosh^{N}{\left(J \beta \right)} \right)}$
  - Haskell: $\log{\left(\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N} \right)} - \frac{J N \beta \left(2 \sinh{\left(J \beta \right)} \left(2 \cosh{\left(J \beta \right)}\right)^{N - 1} + 2 \cosh{\left(J \beta \right)} \left(2 \sinh{\left(J \beta \right)}\right)^{N - 1}\right)}{\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N}}$
- $C_V$
  - SymPy: $- \beta^{2} \left(- \frac{\frac{J^{2} N^{2} \left(2 \sinh{\left(J \beta \right)}\right)^{N} \cosh^{2}{\left(J \beta \right)}}{\sinh^{2}{\left(J \beta \right)}} + \frac{J^{2} N^{2} \left(2 \cosh{\left(J \beta \right)}\right)^{N} \sinh^{2}{\left(J \beta \right)}}{\cosh^{2}{\left(J \beta \right)}} + J^{2} N \left(2 \sinh{\left(J \beta \right)}\right)^{N} - \frac{J^{2} N \left(2 \sinh{\left(J \beta \right)}\right)^{N} \cosh^{2}{\left(J \beta \right)}}{\sinh^{2}{\left(J \beta \right)}} - \frac{J^{2} N \left(2 \cosh{\left(J \beta \right)}\right)^{N} \sinh^{2}{\left(J \beta \right)}}{\cosh^{2}{\left(J \beta \right)}} + J^{2} N \left(2 \cosh{\left(J \beta \right)}\right)^{N}}{\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N}} - \frac{\left(- \frac{J N \left(2 \sinh{\left(J \beta \right)}\right)^{N} \cosh{\left(J \beta \right)}}{\sinh{\left(J \beta \right)}} - \frac{J N \left(2 \cosh{\left(J \beta \right)}\right)^{N} \sinh{\left(J \beta \right)}}{\cosh{\left(J \beta \right)}}\right) \left(\frac{J N \left(2 \sinh{\left(J \beta \right)}\right)^{N} \cosh{\left(J \beta \right)}}{\sinh{\left(J \beta \right)}} + \frac{J N \left(2 \cosh{\left(J \beta \right)}\right)^{N} \sinh{\left(J \beta \right)}}{\cosh{\left(J \beta \right)}}\right)}{\left(\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N}\right)^{2}}\right)$
  - Haskell: $- \beta^{2} \left(\frac{\left(2 J N \sinh{\left(J \beta \right)} \left(2 \cosh{\left(J \beta \right)}\right)^{N - 1} + 2 J N \cosh{\left(J \beta \right)} \left(2 \sinh{\left(J \beta \right)}\right)^{N - 1}\right)^{2}}{\left(\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N}\right)^{2}} - \frac{4 J^{2} N \sinh^{2}{\left(J \beta \right)} \left(2 \cosh{\left(J \beta \right)}\right)^{N - 2} \left(N - 1\right) + 4 J^{2} N \cosh^{2}{\left(J \beta \right)} \left(2 \sinh{\left(J \beta \right)}\right)^{N - 2} \left(N - 1\right) + 2 J^{2} N \sinh{\left(J \beta \right)} \left(2 \sinh{\left(J \beta \right)}\right)^{N - 1} + 2 J^{2} N \cosh{\left(J \beta \right)} \left(2 \cosh{\left(J \beta \right)}\right)^{N - 1}}{\left(2 \sinh{\left(J \beta \right)}\right)^{N} + \left(2 \cosh{\left(J \beta \right)}\right)^{N}}\right)$

## oscillator-sum

Z = $\sum_{n=0}^{\infty} e^{-\beta\hbar\omega(n+1/2)}$

- $F$
  - SymPy: $\frac{\hbar \omega}{2} + \frac{\log{\left(1 - e^{- \beta \hbar \omega} \right)}}{\beta}$
  - Haskell: $\frac{\frac{\beta \hbar \omega}{2} + \log{\left(1 - e^{- \beta \hbar \omega} \right)}}{\beta}$
- $U$
  - SymPy: $\frac{\hbar \omega}{2 \tanh{\left(\frac{\beta \hbar \omega}{2} \right)}}$
  - Haskell: $\frac{\hbar \omega}{2} + \frac{\hbar \omega}{e^{\beta \hbar \omega} - 1}$
- $S$
  - SymPy: $- \frac{\beta \hbar \omega}{2} + \frac{\beta \hbar \omega}{2 \tanh{\left(\frac{\beta \hbar \omega}{2} \right)}} - \log{\left(1 - e^{- \beta \hbar \omega} \right)}$
  - Haskell: $\frac{\beta \hbar \omega}{e^{\beta \hbar \omega} - 1} - \log{\left(1 - e^{- \beta \hbar \omega} \right)}$
- $C_V$
  - SymPy: $\frac{\beta^{2} \hbar^{2} \omega^{2}}{4 \sinh^{2}{\left(\frac{\beta \hbar \omega}{2} \right)}}$
  - Haskell: $\frac{\beta^{2} \hbar^{2} \omega^{2} e^{\beta \hbar \omega}}{\left(e^{\beta \hbar \omega} - 1\right)^{2}}$
