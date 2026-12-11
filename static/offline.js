/* Compatibility notice for old standalone integrations.
   Calculations run exclusively in the local Python backtest engine. */
(function (root) {
  'use strict';
  const message = '백테스트는 로컬 서버에서 실행합니다. 서버를 시작한 뒤 http://127.0.0.1:8765/backtest 에 접속하세요.';
  async function api() { throw new Error(message); }
  function backtest() { throw new Error(message); }
  root.FolioOffline = {api, backtest};
  if (typeof module !== 'undefined') module.exports = root.FolioOffline;
})(typeof window !== 'undefined' ? window : globalThis);
