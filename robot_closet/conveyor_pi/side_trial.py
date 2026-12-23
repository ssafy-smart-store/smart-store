"""Compare side markers without changing the order or motor controllers."""
import numpy as np


def upright_edges(quad):
    box = np.asarray(quad, dtype=float).reshape(4, 2)
    for p, q in zip(box, np.roll(box, -1, axis=0)):
        if p[1] > q[1]:
            p, q = q, p
        length = np.linalg.norm(q-p)
        if length >= 12 and q[1]-p[1] >= .8*length:
            yield p, q, length, box.mean(0)-(p+q)/2


def adjacent_faces(first, second):
    """Look for two upright labels sharing a projected carton edge."""
    for start, end, length, u in upright_edges(first):
        axis = (end-start)/length
        normal = np.array([-axis[1], axis[0]])
        for p, q, other, v in upright_edges(second):
            if np.dot(q-p, axis) < .95*other:
                continue
            scale = min(length, other)
            if max(np.linalg.norm(start-p), np.linalg.norm(end-q)) > .24*scale:
                continue
            # The faces must be on opposite sides of a fold, not in a flat row.
            if np.dot(u, normal)*np.dot(v, normal) >= 0:
                continue
            if min(np.linalg.norm(u), np.linalg.norm(v)) < .12*scale:
                continue
            if np.dot(u,v) > -.90*np.linalg.norm(u)*np.linalg.norm(v):
                return True
    return False


def group_faces(hits):
    """Keep crowded or conflicting observations separate for manual review."""
    if len(hits) == 2:
        first, second = hits
        if first[0] == second[0] and adjacent_faces(first[1],second[1]):
            return [first[0]]
    return sorted(hit[0] for hit in hits)
