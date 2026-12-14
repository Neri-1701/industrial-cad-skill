# Industrial CAD

Skill en español para convertir planos en una revisión 3D. El asistente interpreta el plano y prepara JSON. CadQuery genera geometría local, reimporta STEP y crea un visor HTML autónomo.

## Empezar con Claude, Gemini o ChatGPT

Adjunta INSTRUCCIONES.md junto al PDF autorizado o usa el paquete completo en un entorno con acceso a archivos y Python. Si tu agente reconoce SKILL.md, apunta a la carpeta industrial-cad. En un chat que solo admite texto, pega las instrucciones y el JSON de ejemplo de la familia elegida.

> Usa industrial-cad con este PDF. Revisa todas las hojas y crea el modelo preliminar en mm. Entrega el JSON, las cotas, STEP, HTML y validación. Señala medidas típicas y pendientes. Si careces de CadQuery, devuélveme el JSON listo para ejecutar.

## Probar localmente

Desde la raíz del paquete en macOS o Linux con Python 3.12

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt
.venv/bin/python scripts/build.py examples/piping.json --out out/tubos
.venv/bin/python scripts/build.py examples/vessel.json --out out/equipo
```

Abre index.html de cada salida. Arrastra para girar y selecciona una pieza para aislarla. Cada carpeta incluye model.step, parts.csv, input.json y validation.json. Usa un destino nuevo por revisión. Para cambiar una familia compartida edita library en la entrada y regenera.

Los ejemplos son ficticios. Se validan sólidos, centros y volúmenes con tolerancias de intercambio de 0.01 mm y 0.001 % relativo. El motor deja pendientes interferencias, fabricación y cálculo mecánico. Los modelos con interiores complejos, accesorios especiales, boquillas axiales o varios diámetros requieren ampliar las plantillas.

Mantén las entradas privadas fuera del repositorio. El visor contiene geometría y texto del modelo. Comparte cada resultado solo con destinatarios autorizados.
