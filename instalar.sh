#!/usr/bin/env bash
# Instalador para Debian y derivados
set -euo pipefail
DIR="$(cd "$(dirname "$(readlink -f "$0")")" && pwd)"

sudo apt-get update
sudo apt-get install -y python3 python3-venv ffmpeg

python3 -m venv "$DIR/.venv"
"$DIR/.venv/bin/pip" install --upgrade pip
"$DIR/.venv/bin/pip" install --upgrade -r "$DIR/requirements.txt"

# Lanzador: usa el venv y conserva la carpeta actual
mkdir -p "$HOME/.local/bin"
cat > "$HOME/.local/bin/ytmp3" <<EOL
#!/usr/bin/env bash
exec "$DIR/.venv/bin/python" "$DIR/descargar.py" "\$@"
EOL
chmod +x "$HOME/.local/bin/ytmp3"

echo "Listo. Ejecuta: ytmp3 'URL'"
echo "Si 'ytmp3' no se encuentra, cierra sesión y vuelve a entrar (~/.local/bin en el PATH)."
