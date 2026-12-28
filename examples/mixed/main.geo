// Geode importing both a Geode module and a Python module (D3.3).

import geometry
import geometry.Vector
import stats

let vectors: List[Vector] = [Vector(x=3.0, y=4.0), Vector(x=1.0, y=0.0)]
let total: Vector = geometry.add(vectors[0], vectors[1])
print(total)

let doubled: List[Vector] = list(map(geometry.scale|2.0|, vectors))
let lengths: List[float] = []
for v: Vector in doubled {
    lengths.append(v.length())
}
print(stats.summary(lengths))
