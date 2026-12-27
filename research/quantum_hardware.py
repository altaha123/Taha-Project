"""Check the shortlist on IBM hardware or Qiskit's exact local statevector.

Reads a saved /ideas/quantum JSON response. Only the four numeric inputs become
circuit angles. No broker data, symbol, price, client or headline is transmitted.
No hardware calls unless --ibm-backend is explicitly provided.
"""
import argparse
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'backend'))
import quantum_circuit as qc


def encoding(features):
    from qiskit import QuantumCircuit
    c = QuantumCircuit(4)
    for gate, i, arg in qc.circuit(features):
        if gate == 'cz':
            c.cz(i, arg)
        else:
            c.ry(arg, i)
    return c


def probabilities(circuits, backend_name):
    if not backend_name:
        from qiskit.quantum_info import Statevector
        return [float(Statevector.from_instruction(c).probabilities()[0]) for c in circuits]
    from qiskit.transpiler import generate_preset_pass_manager
    from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2
    backend = QiskitRuntimeService().backend(backend_name)
    pm = generate_preset_pass_manager(backend=backend, optimization_level=2)
    for circuit in circuits:
        circuit.measure_all()
    job = SamplerV2(mode=backend).run(pm.run(circuits), shots=4096)
    print('IBM job', job.job_id(), file=sys.stderr)
    return [r.data.meas.get_counts().get('0000', 0)/4096 for r in job.result()]


def rerank(board, backend_name=None):
    rows = board['rows']
    if not rows:
        return []
    if board['version'] != 'twenty-1' or len(rows) > 15:
        raise ValueError('Unsupported shortlist')
    circuits = [encoding(r['inputs']).compose(encoding(ref).inverse()) for r in rows for ref in qc.REFERENCES]
    p = probabilities(circuits, backend_name)
    result = []
    for i, r in enumerate(rows):
        contrast = p[2*i]-p[2*i+1]
        score = r['score'] + board['quantum_weight']*(contrast-r['quantum'])
        result.append(dict(symbol=r['symbol'], original_rank=i+1, contrast=round(contrast, 6), score=round(score, 4)))
    return sorted(result, key=lambda r: (-r['score'], r['symbol']))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('snapshot', type=Path)
    parser.add_argument('--ibm-backend', help='Explicitly submit up to 30 circuits to this IBM backend. May incur charges.')
    args = parser.parse_args()
    board = json.loads(args.snapshot.read_text())['twenty']
    print(json.dumps(dict(session=board['session'], engine=args.ibm_backend or 'Qiskit local statevector',
                          comparison=rerank(board, args.ibm_backend)), indent=2))
