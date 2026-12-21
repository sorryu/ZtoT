"""벤치마크·골든 데이터용 예제. `frontend/src/pages/HomePage.tsx`의 `EXAMPLES`와 같은 입력이다."""

EXAMPLES = [
    {
        "id": "two-level",
        "latex": r"1 + e^{-\beta \epsilon}",
        "variable": "beta",
        "params": {"epsilon": 1.0},
        "temperature": 1.0,
    },
    {
        "id": "quantum-oscillator",
        "latex": r"\frac{1}{2\sinh(\beta\hbar\omega/2)}",
        "variable": "beta",
        "params": {"hbar": 1.0, "omega": 1.0},
        "temperature": 1.0,
    },
    {
        "id": "ideal-gas",
        "latex": r"\frac{V^N}{N!} \left(\frac{2\pi m}{\beta h^2}\right)^{3N/2}",
        "variable": "beta",
        "params": {"V": 1.0, "N": 50.0, "m": 1.0, "h": 1.0},
        "temperature": 1.0,
    },
    {
        "id": "paramagnet",
        "latex": r"(2\cosh(\beta\mu B))^N",
        "variable": "beta",
        "params": {"mu": 1.0, "B": 1.0, "N": 20.0},
        "temperature": 1.0,
    },
    {
        "id": "einstein-solid",
        "latex": r"\left(\frac{1}{2\sinh(\beta\epsilon/2)}\right)^{3N}",
        "variable": "beta",
        "params": {"epsilon": 1.0, "N": 10.0},
        "temperature": 1.0,
    },
    {
        "id": "ising-ring",
        "latex": r"(2\cosh(\beta J))^N + (2\sinh(\beta J))^N",
        "variable": "beta",
        "params": {"J": 1.0, "N": 8.0},
        "temperature": 1.0,
    },
    {
        "id": "oscillator-sum",
        "latex": r"\sum_{n=0}^{\infty} e^{-\beta\hbar\omega(n+1/2)}",
        "variable": "beta",
        "params": {"hbar": 1.0, "omega": 1.0},
        "temperature": 1.0,
    },
]
