# Aplicacion CLI para descargar audio de playslist y videos de youtube "bajador"

## ejecucion:
```bash
chmod +x instalar.sh
./instalar.sh

# ejemplo de uso:
ytmp3 https://www.youtube.com/watch?v=jNQXAC9IVRw

# de no querer instalarlo basta con crear una variable de entorno, instalar los requerimientos y ejecutarlo.
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python3 descargar.py
```
