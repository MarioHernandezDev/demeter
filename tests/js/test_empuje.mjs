// node tests/js/test_empuje.mjs
import assert from "node:assert/strict";
import { empuje } from "../../assets/gemelo/empuje.js";

assert.deepEqual(empuje(400, 300, 800, 600), [0, 0]); // en el centro no se mueve
assert.deepEqual(empuje(0, 300, 800, 600), [-14, 0]); // pegado a la izquierda: a tope hacia la izquierda
assert.deepEqual(empuje(799, 599, 800, 600), [14, 14]); // esquina de abajo a la derecha
const [dx] = empuje(28, 300, 800, 600);
assert.ok(dx < 0 && dx > -14); // a medio borde, más despacio
console.log("4 pruebas de empuje correctas");
