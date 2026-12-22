;(function () {
  var splash = document.getElementById('splash')
  if (!splash) return
  var statusEl = splash.querySelector('p')
  var timeEl = document.getElementById('splash-time')
  var barEl = document.getElementById('splash-bar')
  var skipBtn = document.getElementById('splash-skip')
  var done = false
  var start = Date.now()
  var controller = new AbortController()
  var timeoutId = null
  var iv = null

  function setStatus(msg) {
    if (statusEl) statusEl.textContent = msg
  }
  function hide() {
    if (!splash) return
    splash.remove()
    splash = null
  }
  function updateTime() {
    if (done) return
    var elapsed = Math.round((Date.now() - start) / 1000)
    if (timeEl) timeEl.textContent = elapsed + 's'
    if (barEl) barEl.style.width = Math.min(95, (elapsed / 60) * 100) + '%'
  }
  function finish() {
    done = true
    clearTimeout(timeoutId)
    clearInterval(iv)
  }
  // Thử lại một lần để máy vừa bật không bị báo lỗi oan.
  function probe(url, options, attempt) {
    attempt = attempt || 1
    return fetch(url, options).then(
      function (r) {
        if (!r.ok) throw Error(String(r.status))
        return r.json()
      },
      function (error) {
        if (attempt >= 2 || controller.signal.aborted) throw error
        return new Promise(function (resolve) {
          setTimeout(resolve, 1500)
        }).then(function () {
          return probe(url, options, attempt + 1)
        })
      },
    )
  }
  function tts() {
    return probe('/api/tts/voices?probe=1', {
      cache: 'no-store',
      signal: controller.signal,
    }).then(function (data) {
      if (!data || !Array.isArray(data.voices) || !data.voices.length) throw Error('tts-empty')
      return true
    })
  }
  function engine() {
    return probe(
      '/api/xiangqi/move',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          fen: 'rnbakabnr/9/1c5c1/p1p1p1p1p/9/9/P1P1P1P1P/1C5C1/9/RNBAKABNR w - - 0 1',
          movetime: 100,
        }),
        signal: controller.signal,
      },
    ).then(function (data) {
      if (!data || typeof data.move !== 'string' || !data.move) throw Error('engine-empty')
      return true
    })
  }

  timeoutId = setTimeout(function () {
    controller.abort()
  }, 60000)

  Promise.allSettled([tts(), engine()]).then(function (results) {
    if (done) return
    finish()
    var ready = results.every(function (result) {
      return result.status === 'fulfilled'
    })
    if (ready) {
      setStatus('Sẵn sàng!')
      if (barEl) barEl.style.width = '100%'
      setTimeout(hide, 300)
    } else {
      hide()
    }
  })
  iv = setInterval(updateTime, 1000)
  updateTime()
  if (skipBtn)
    skipBtn.onclick = function () {
      finish()
      controller.abort()
      hide()
    }
})()
