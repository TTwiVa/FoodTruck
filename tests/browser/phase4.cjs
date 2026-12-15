// The control script must be scoped to the isolated Compose test project.
const assert = require('node:assert/strict')
const { execFile } = require('node:child_process')
const { mkdir, readFile } = require('node:fs/promises')
const { join } = require('node:path')
const { promisify } = require('node:util')
const { chromium } = require('playwright-core')

const base = new URL(process.env.FOODTRUCK_TEST_URL)
assert.equal(base.hostname, 'localhost')
assert.ok(base.port)
const password = process.env.FOODTRUCK_TEST_PASSWORD
const captures = process.env.FOODTRUCK_TEST_CAPTURES
const controlFile = process.env.FOODTRUCK_TEST_CONTROL
assert.ok(password && captures && controlFile)
const pause = ms => new Promise(resolve => setTimeout(resolve, ms))
const run = promisify(execFile)

async function control(action) {
  const result = await run('powershell.exe', [
    '-NoProfile', '-ExecutionPolicy', 'RemoteSigned', '-File', controlFile, action,
  ], { windowsHide: true, timeout: 75000 })
  return result.stdout.trim()
}

async function until(predicate, message, timeout = 8000) {
  const deadline = performance.now() + timeout
  while (performance.now() < deadline) {
    if (await predicate()) return
    await pause(60)
  }
  throw new Error(message)
}

async function login(page) {
  await page.goto('/admin/login')
  await page.getByLabel('관리자 비밀번호').fill(password)
  await page.getByRole('button', { name: '로그인', exact: true }).click()
  await page.waitForURL('**/admin')
  await page.getByText('연결됨', { exact: true }).waitFor()
}

async function stream(context) {
  const cookie = (await context.cookies()).map(item => item.name + '=' + item.value).join('; ')
  const controller = new AbortController()
  const start = performance.now()
  const response = await fetch(new URL('/api/admin/events', base), {
    headers: { Cookie: cookie, 'Accept-Encoding': 'gzip', Accept: 'text/event-stream' },
    signal: controller.signal,
  })
  assert.equal(response.status, 200)
  assert.match(response.headers.get('content-type'), /^text\/event-stream/)
  assert.equal(response.headers.get('content-encoding'), null)
  assert.equal(response.headers.get('cache-control'), 'no-cache')
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  const first = await reader.read()
  assert.match(decoder.decode(first.value), /retry: 3000/)
  return { reader, controller, start, initial: performance.now() - start, decoder }
}

async function waitForHeartbeat(probe) {
  let buffer = ''
  const timer = setTimeout(() => probe.controller.abort(), 24000)
  try {
    while (!buffer.includes(': heartbeat')) {
      const chunk = await probe.reader.read()
      assert.equal(chunk.done, false)
      buffer += probe.decoder.decode(chunk.value, { stream: true })
    }
    assert.ok(performance.now() - probe.start >= 19500)
    assert.ok(performance.now() - probe.start < 24000)
    for (const line of buffer.split('\n').filter(line => line.startsWith('data:'))) {
      assert.match(line, /^data: \{"kind":"(business|orders|inventory)"\}$/)
    }
    console.log('Caddy initial SSE frame', Math.round(probe.initial), 'ms, heartbeat',
      Math.round(performance.now() - probe.start), 'ms, uncompressed')
  } finally {
    clearTimeout(timer)
    probe.controller.abort()
  }
}

async function verifyClosure(probe, description) {
  const timer = setTimeout(() => probe.controller.abort(), 5000)
  const start = performance.now()
  try {
    while (!(await probe.reader.read()).done) { /* Drain frames until the server closes. */ }
    console.log(description, Math.round(performance.now() - start), 'ms')
  } finally { clearTimeout(timer); probe.controller.abort() }
}

async function main() {
  await mkdir(captures, { recursive: true })
  const browser = await chromium.launch({ executablePath: process.env.FOODTRUCK_CHROME, headless: true })
  try {
    const operator = await browser.newContext({ baseURL: base.origin, viewport: { width: 1100, height: 850 }, acceptDownloads: true })
    const admin = await operator.newPage()
    const customer = await browser.newContext({ baseURL: base.origin, viewport: { width: 360, height: 800 }, isMobile: true })
    const guest = await customer.newPage()
    const streams = []
    const ordersReads = []
    const detailReads = []
    admin.on('request', request => {
      const path = new URL(request.url()).pathname
      if (path === '/api/admin/events') streams.push(performance.now())
      if (path === '/api/admin/orders' && request.method() === 'GET') ordersReads.push(performance.now())
    })
    guest.on('request', request => {
      if (/\/api\/orders\/[A-Za-z0-9_-]{22,}$/.test(new URL(request.url()).pathname)) detailReads.push(performance.now())
    })
    const api = async (path, { method = 'GET', data, key, guest: publicRequest } = {}) => {
      const response = await (publicRequest ? customer.request : operator.request).fetch('/api' + path, {
        method, data, headers: key ? { Origin: base.origin, 'Idempotency-Key': key } : { Origin: base.origin },
      })
      assert.ok(response.ok(), path + ' HTTP ' + response.status())
      return response.json()
    }
    const card = number => admin.getByRole('article', { name: String(number).padStart(3, '0') + '번 주문' })
    const connected = () => admin.getByText('연결됨', { exact: true }).waitFor({ timeout: 15000 })
    const newMobile = key => api('/orders', { method: 'POST', guest: true, key,
      data: { items: [{ menu_id: 1, quantity: 1 }] } })
    async function cook(number) {
      await card(number).getByRole('button', { name: '조리 시작' }).click()
      await card(number).getByRole('button', { name: '조리 완료' }).click()
      await card(number).getByText('음식 준비 완료', { exact: true }).waitFor()
    }
    async function pay(number, method) {
      await card(number).getByRole('button', { name: '결제 기록', exact: true }).click()
      await card(number).getByLabel('결제 수단').selectOption(method)
      await card(number).getByRole('button', { name: '결제 기록 확인' }).click()
    }

    await login(admin)
    assert.equal((await api('/admin/menus')).items.length, 0)
    const heartbeat = await stream(operator)
    const heartbeatResult = waitForHeartbeat(heartbeat).then(() => null, error => error)
    await admin.getByRole('link', { name: '메뉴·재고' }).click()
    for (const [name, price] of [['테스트 소금 꼬치', '2500'], ['테스트 양념 꼬치', '3200']]) {
      const form = admin.locator('.add-menu')
      await form.getByLabel('메뉴 이름').fill(name)
      await form.getByLabel('판매 단위').fill('1꼬치')
      await form.getByLabel('가격 (원)').fill(price)
      await form.getByRole('button', { name: '메뉴 추가' }).click()
      await admin.getByRole('article', { name: name + ' 관리' }).waitFor()
    }
    await admin.getByRole('link', { name: '설정', exact: true }).click()
    await admin.getByLabel('은행명').fill('테스트은행')
    await admin.getByLabel('계좌번호').fill('000-000-000')
    await admin.getByLabel('예금주').fill('검증용')
    await admin.getByLabel('모바일 주문당 최대 수량').fill('12')
    await admin.getByRole('button', { name: '설정 저장' }).click()
    await admin.getByText('설정을 저장했습니다.').waitFor()
    assert.equal((await api('/business/status')).mobile_max_quantity, 12)
    await admin.getByRole('link', { name: '영업 관리' }).click()
    await admin.getByLabel('테스트 소금 꼬치 초기 재고').fill('8')
    await admin.getByLabel('테스트 양념 꼬치 초기 재고').fill('8')
    await admin.getByRole('button', { name: '영업 시작' }).click()
    await admin.getByRole('button', { name: '주문 마감', exact: true }).waitFor()
    await admin.getByRole('link', { name: '주문 대기열' }).click()
    await admin.getByText('해당 상태의 주문이 없습니다.').waitFor()
    assert.equal(streams.length, 1)

    await guest.goto('/')
    await guest.getByRole('button', { name: '테스트 소금 꼬치 수량 추가' }).click()
    const started = performance.now()
    await guest.getByRole('button', { name: '주문 접수', exact: true }).click()
    await card(1).getByText('새 주문').waitFor({ timeout: 2000 })
    const orderLatency = performance.now() - started
    assert.ok(orderLatency < 2000)
    console.log('M4 new mobile order visible in', Math.round(orderLatency), 'ms')
    await guest.getByText('운영자 확인 대기', { exact: true }).waitFor()
    await cook(1)
    await guest.getByText('테스트은행 000-000-000 · 검증용').waitFor({ timeout: 6500 })
    await pay(1, 'CARD')
    await guest.getByText('결제 상태 · 결제 완료', { exact: true }).waitFor({ timeout: 6500 })
    assert.equal(await guest.getByRole('heading', { name: '현장 결제 안내' }).count(), 0)
    const paidReads = detailReads.length
    await guest.screenshot({ path: join(captures, 'customer-paid.png'), fullPage: true })

    await admin.getByRole('link', { name: '현장 주문', exact: true }).first().click()
    await admin.getByRole('button', { name: '테스트 양념 꼬치 수량 추가' }).click()
    await admin.getByRole('button', { name: '주문 접수', exact: true }).click()
    await admin.getByText('002', { exact: true }).waitFor()
    await admin.getByRole('link', { name: '대기열로 돌아가기' }).click()
    await cook(2)
    await pay(2, 'BANK_TRANSFER')
    await admin.getByRole('button', { name: '전체', exact: true }).click()
    await card(2).getByText('계좌이체', { exact: true }).waitFor()

    const heartbeatFailure = await heartbeatResult
    if (heartbeatFailure) throw heartbeatFailure

    // Break only EventSource reconnections. Regular REST stays available after the restart.
    const rejectStream = route => route.abort()
    await admin.route('**/api/admin/events', rejectStream)
    const restart = performance.now()
    await control('restart')
    await admin.getByText('연결 끊김 / 자동 조회 중', { exact: true }).waitFor({ timeout: 18000 })
    assert.ok(performance.now() - restart >= 10000)
    await newMobile('fallback-order')
    await card(3).waitFor({ timeout: 6500 })
    const recoveredFrom = performance.now()
    await newMobile('reconnect-order')
    await admin.unroute('**/api/admin/events', rejectStream)
    await connected()
    await card(4).waitFor({ timeout: 2000 })
    console.log('M4 restart+fallback recovered, SSE reconnect took',
      Math.round(performance.now() - recoveredFrom), 'ms after removing the stream block')
    await pause(800)
    const afterReconnect = ordersReads.length
    await pause(5300)
    assert.equal(ordersReads.length, afterReconnect, 'Fallback REST polling must stop after SSE recovery')
    assert.equal(detailReads.length, paidReads, 'Real PAID status must stop customer polling')

    await admin.getByRole('link', { name: '영업 관리' }).click()
    admin.once('dialog', dialog => dialog.accept())
    await admin.getByRole('button', { name: '주문 마감', exact: true }).click()
    await admin.getByText('접수·조리 중 주문 2건을 먼저 처리해 주세요.').waitFor()
    assert.ok(await admin.getByRole('button', { name: '영업 종료' }).isDisabled())
    const closedOrder = await customer.request.post('/api/orders', {
      headers: { 'Idempotency-Key': 'blocked-after-closing' },
      data: { items: [{ menu_id: 1, quantity: 1 }] },
    })
    assert.equal(closedOrder.status(), 409)
    await admin.getByRole('link', { name: '주문 대기열' }).click()
    await cook(3)
    await card(4).getByRole('button', { name: '주문 취소' }).click()
    await card(4).getByLabel('취소 사유').fill('테스트 취소')
    await card(4).getByRole('button', { name: '취소 확인' }).click()
    await card(4).waitFor({ state: 'hidden' })
    await admin.getByRole('link', { name: '영업 관리' }).click()
    await admin.getByText('미결제 1건 · 2,500원').waitFor()
    assert.ok(await admin.getByRole('button', { name: '영업 종료' }).isDisabled())
    await admin.screenshot({ path: join(captures, 'closing-review.png'), fullPage: true })
    await admin.getByLabel('미결제 주문을 확인했습니다').check()
    await admin.getByRole('button', { name: '영업 종료' }).click()
    await admin.getByRole('link', { name: '종료 회차 이력 열기' }).click()
    await admin.getByRole('heading', { name: '조회 범위 합계' }).waitFor()
    await admin.screenshot({ path: join(captures, 'sales-history.png'), fullPage: true })
    const download = admin.waitForEvent('download')
    await admin.getByRole('button', { name: 'CSV 다운로드' }).click()
    const csv = await download
    const contents = await readFile(await csv.path())
    assert.equal(contents.subarray(0, 3).toString('hex'), 'efbbbf')
    assert.equal(contents.toString('utf8').trim().split('\n').length, 5)
    assert.match(csv.suggestedFilename(), /session-1\.csv$/)
    assert.ok(!contents.toString('utf8').includes('000-000-000'))

    const historyQuery = new URL(admin.url()).search
    const before = await api('/admin/history' + historyQuery)
    assert.equal(before.summary.order_count, 4)
    assert.equal(before.summary.paid_total, 5700)
    assert.equal(before.summary.card_total, 2500)
    assert.equal(before.summary.bank_transfer_total, 3200)
    assert.equal(before.summary.unpaid_total, 2500)
    assert.equal(before.summary.cancelled_total, 2500)
    const snapshot = JSON.parse(await control('snapshot'))
    const replacementStart = performance.now()
    await control('recreate')
    await connected()
    assert.deepEqual(JSON.parse(await control('snapshot')), snapshot)
    assert.deepEqual(await api('/admin/history' + historyQuery), before)
    console.log('M4 backend recreation, reconnect and persisted totals verified in',
      Math.round(performance.now() - replacementStart), 'ms')
    console.log('Persistent totals', JSON.stringify(before.summary))

    const logoutStream = await stream(operator)
    await admin.getByRole('button', { name: '로그아웃', exact: true }).click()
    await admin.waitForURL('**/admin/login')
    await verifyClosure(logoutStream, 'M4 logout closed the Caddy stream in')

    await login(admin)
    const expiredStream = await stream(operator)
    await control('expire')
    await verifyClosure(expiredStream, 'M4 expired session closed the Caddy stream in')
    await admin.waitForURL('**/admin/login', { timeout: 8000 })
    assert.equal((await operator.request.get('/api/admin/events')).status(), 401)
    console.log('Phase 4 browser integration PASS')
  } finally { await browser.close() }
}

main().catch(error => {
  console.error(error.message.replace(/\/orders\/[A-Za-z0-9_-]{22,}/g, '/orders/[redacted]'))
  process.exitCode = 1
})
