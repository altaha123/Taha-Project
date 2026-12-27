"""Four-qubit fidelity features. The same gate list drives NumPy and optional hardware."""
import numpy as np

# Compare the encoding with two fixed profiles, in the order price, delivery,
# disclosed buyers and company events. These are research hypotheses.
REFERENCES = ((.6, .6, .4, .6), (-.6, -.6, -.4, -.6))


def circuit(x):
    # The second data rotation makes the CZ layer survive U(ref)^dagger U(x).
    return ([('ry', i, np.pi/2 + v*.9) for i, v in enumerate(x)]
            + [('cz', 0, 1), ('cz', 1, 2), ('cz', 2, 3), ('cz', 3, 0)]
            + [('ry', i, v*.8) for i, v in enumerate(x)])


def state(x):
    psi = np.zeros(16)
    psi[0] = 1.
    for gate, i, arg in circuit(x):
        if gate == 'cz':
            mask = (1 << i) | (1 << arg)
            psi[(np.arange(16) & mask) == mask] *= -1
        else:
            pair = psi.reshape(-1, 2, 1 << i)
            a, b = pair[:, 0].copy(), pair[:, 1].copy()
            c, s = np.cos(arg/2), np.sin(arg/2)
            pair[:, 0], pair[:, 1] = c*a - s*b, s*a + c*b
    return psi


_ANCHORS = np.array([state(x) for x in REFERENCES])


def contrast(x):
    high, low = (_ANCHORS @ state(x))**2
    return float(high-low)
