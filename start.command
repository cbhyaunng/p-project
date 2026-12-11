#!/bin/zsh
cd "${0:A:h}"
echo 'Finvestige: http://localhost:8765 를 브라우저에서 여세요.'
echo '종료하려면 이 창에서 Control+C를 누르세요.'
if [[ -x .venv/bin/python ]]; then
  exec .venv/bin/python server.py --port 8765
else
  exec python3 server.py --port 8765
fi
