// Run against an isolated development DB with an initialized administrator.
const assert = require('node:assert/strict')
const { mkdir } = require('node:fs/promises')
const { join } = require('node:path')
const { chromium } = require('playwright-core')

const base = new URL(process.env.FOODTRUCK_TEST_URL)
assert.equal(base.hostname, 'localhost')
assert.ok(base.port, 'Use an isolated Compose project on a dedicated port')
const password = process.env.FOODTRUCK_TEST_PASSWORD
const captures = process.env.FOODTRUCK_TEST_CAPTURES
assert.ok(password && captures)
const chrome = process.env.FOODTRUCK_CHROME
const menuNames = ['테스트 기본 꼬치', '테스트 매운 꼬치', '테스트 소금 꼬치', '테스트 마라 꼬치', '테스트 특제 꼬치']
const sleep = ms => new Promise(resolve => setTimeout(resolve, ms))

async function until(check, message, timeout = 8000) {
  const deadline = performance.now() + timeout
  while (performance.now() < deadline) {
    if (await check()) return
    await sleep(60)
  }
  throw new Error(message)
}

async function layout(page) {
  assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth))
  assert.ok(await page.locator('button, a.button').evaluateAll(nodes => nodes
    .filter(node => node.getClientRects().length)
    .every(node => node.getBoundingClientRect().height >= 44)))
}

async function visibility(page, value) {
  await page.evaluate(state => {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: state })
    document.dispatchEvent(new Event('visibilitychange'))
  }, value)
}

async function main() {
  await mkdir(captures, { recursive: true })
  const browser = await chromium.launch({ executablePath: chrome, headless: true })
  try {
    const operator = await browser.newContext({ baseURL: base.origin, viewport: { width: 1024, height: 800 } })
    const admin = await operator.newPage()
    const mobile = await browser.newContext({
      baseURL: base.origin, viewport: { width: 360, height: 800 }, isMobile: true,
      deviceScaleFactor: 1, hasTouch: true,
    })
    const guest = await mobile.newPage()
    const adminCall = async path => {
      const response = await operator.request.get('/api/admin/' + path)
      assert.equal(response.status(), 200)
      return response.json()
    }
    await admin.goto('/admin/menus')
    await admin.waitForURL('**/admin/login')
    await admin.getByLabel('관리자 비밀번호').fill(password)
    await admin.getByRole('button', { name: '로그인', exact: true }).click()
    await admin.waitForURL('**/admin')
    await admin.getByRole('link', { name: '메뉴·재고' }).click()
    assert.equal((await adminCall('menus')).items.length, 0, 'Use an empty test menu table')
    for (const [index, name] of menuNames.entries()) {
      const form = admin.locator('.add-menu')
      await form.getByLabel('메뉴 이름').fill(name)
      await form.getByLabel('판매 단위').fill('1꼬치')
      await form.getByLabel('가격 (원)').fill(String(1800 + index * 200))
      await form.getByLabel('표시 순서').fill(String(index + 1))
      await form.getByRole('button', { name: '메뉴 추가', exact: true }).click()
      await admin.getByRole('article', { name: name + ' 관리' }).waitFor()
    }
    const editedMenu = admin.getByRole('article', { name: menuNames[0] + ' 관리' })
    await editedMenu.getByLabel('가격 (원)').fill('1900')
    await editedMenu.getByRole('button', { name: '메뉴 저장', exact: true }).click()
    await until(async () => (await adminCall('menus')).items[0].price === 1900, 'Menu price did not update')
    await admin.getByRole('link', { name: '영업 관리' }).click()
    for (const [index, name] of menuNames.entries()) {
      await admin.getByLabel(name + ' 초기 재고').fill(index === 4 ? '0' : '6')
    }
    await admin.getByRole('button', { name: '영업 시작' }).click()
    await admin.getByRole('button', { name: '모바일 주문 중단' }).waitFor()
    await admin.getByRole('button', { name: '모바일 주문 중단' }).click()
    await admin.getByRole('button', { name: '모바일 주문 재개' }).waitFor()
    await admin.getByRole('button', { name: '모바일 주문 재개' }).click()
    await admin.getByRole('button', { name: '모바일 주문 중단' }).waitFor()

    await admin.getByRole('link', { name: '메뉴·재고' }).click()
    const inventoryCard = admin.getByRole('article', { name: menuNames[0] + ' 관리' })
    await inventoryCard.getByLabel('재고 증감').fill('1')
    await inventoryCard.getByLabel('조정 사유').fill('추가 입고 확인')
    await inventoryCard.getByLabel('수동 품절 처리').check()
    await inventoryCard.getByRole('button', { name: '재고 적용' }).click()
    await inventoryCard.getByRole('heading', { name: '현재 재고 7개' }).waitFor()
    await inventoryCard.getByLabel('수동 품절 처리').uncheck()
    await inventoryCard.getByLabel('조정 사유').fill('판매 재개')
    await inventoryCard.getByRole('button', { name: '재고 적용' }).click()
    await until(async () => (await adminCall('menus')).items[0].manual_sold_out === false, 'Manual sold-out did not clear')

    const menus = []
    const reads = []
    guest.on('request', request => {
      const path = new URL(request.url()).pathname
      if (path === '/api/menus') menus.push(performance.now())
      if (request.method() === 'GET' && /^\/api\/orders\/[A-Za-z0-9_-]{22,}$/.test(path)) reads.push(performance.now())
    })
    await guest.goto('/')
    await guest.getByRole('heading', { name: menuNames[0] }).waitFor()
    assert.ok(await guest.getByRole('button', { name: menuNames[4] + ' 수량 추가' }).isDisabled())
    await layout(guest)
    await until(() => menus.length >= 2, '15-second menu polling did not run', 18500)
    assert.ok(menus[1] - menus[0] >= 14900 && menus[1] - menus[0] < 18500)
    await visibility(guest, 'hidden')
    await visibility(guest, 'visible')
    await until(() => menus.length >= 3, 'Menu should refresh upon visibility')
    await guest.getByRole('button', { name: menuNames[0] + ' 수량 추가' }).click()
    await guest.getByRole('button', { name: menuNames[0] + ' 수량 추가' }).click()
    await guest.getByRole('button', { name: menuNames[0] + ' 수량 빼기' }).click()
    await guest.screenshot({ path: join(captures, 'customer-menu.png'), fullPage: true })

    let mobilePosts = 0
    guest.on('request', req => {
      if (req.method() === 'POST' && new URL(req.url()).pathname === '/api/orders') mobilePosts++
    })
    await guest.getByRole('button', { name: '주문 접수', exact: true })
      .evaluate(button => { for (let index = 0; index < 8; index++) button.click() })
    await guest.getByText('운영자 확인 대기', { exact: true }).waitFor()
    assert.equal(mobilePosts, 1)
    assert.equal((await adminCall('orders')).items.length, 1)
    const firstOrderUrl = guest.url()
    await layout(guest)
    console.log('M1 PASS — 360 px menu, quantity controls, order and order details')

    await admin.getByRole('link', { name: '현장 주문' }).click()
    await admin.getByRole('button', { name: menuNames[1] + ' 수량 추가' }).click()
    await admin.getByRole('button', { name: '주문 접수', exact: true }).click()
    await admin.getByText('002', { exact: true }).waitFor()
    await admin.getByRole('link', { name: '대기열로 돌아가기' }).click()
    assert.deepEqual((await adminCall('orders')).items.map(order => [order.order_number, order.source]),
      [[1, 'MOBILE'], [2, 'WALK_IN']])
    const first = admin.getByRole('article', { name: '001번 주문' })
    await first.getByRole('button', { name: '조리 시작' }).click()
    await guest.getByText('조리 중', { exact: true }).waitFor({ timeout: 5900 })
    await first.getByRole('button', { name: '조리 완료' }).click()
    await guest.getByRole('heading', { name: '현장 결제 안내' }).waitFor({ timeout: 5900 })
    await guest.getByText('계좌이체는 현장에서 문의해 주세요.').waitFor()
    assert.ok(reads[1] - reads[0] >= 4900 && reads[1] - reads[0] < 5900)
    const afterCompleted = reads.length
    await until(() => reads.length > afterCompleted, 'Completed unpaid must keep polling', 5900)
    await guest.screenshot({ path: join(captures, 'customer-order.png'), fullPage: true })
    await visibility(guest, 'hidden')
    const beforeHidden = reads.length
    await sleep(5250)
    assert.equal(reads.length, beforeHidden)
    await visibility(guest, 'visible')
    await until(() => reads.length > beforeHidden, 'Visible page should refresh immediately', 1600)

    await guest.getByRole('link', { name: '번호 조회', exact: true }).click()
    await guest.getByLabel('주문 번호').fill('002')
    await guest.getByRole('button', { name: '조회하기' }).click()
    await guest.getByText('002번', { exact: true }).waitFor()
    assert.equal(await guest.getByRole('link', { name: /002번/ }).count(), 0)
    const lookupReads = reads.length
    await sleep(5250)
    assert.equal(reads.length, lookupReads)

    await guest.goto('/')
    await guest.getByRole('heading', { name: menuNames[2] }).waitFor()
    await mobile.setOffline(true)
    await visibility(guest, 'hidden')
    await visibility(guest, 'visible')
    await guest.getByText('연결 확인 중', { exact: true }).waitFor()
    await mobile.setOffline(false)
    await guest.getByText('연결 확인 중', { exact: true }).waitFor({ state: 'hidden', timeout: 6700 })
    await guest.getByRole('button', { name: menuNames[2] + ' 수량 추가' }).click()

    let original
    let committed
    let release
    const applied = new Promise(resolve => { committed = resolve })
    const reloadStarted = new Promise(resolve => { release = resolve })
    const dropFirst = async route => {
      if (route.request().method() !== 'POST') return route.continue()
      original = [route.request().headers()['idempotency-key'], route.request().postData()]
      const upstream = await route.fetch()
      assert.equal(upstream.status(), 201)
      committed()
      await reloadStarted
      await route.abort().catch(() => {})
    }
    await guest.route('**/api/orders', dropFirst, { times: 1 })
    await guest.getByRole('button', { name: '주문 접수', exact: true }).click()
    await Promise.race([applied, sleep(8000).then(() => { throw new Error('Order response loss fixture timed out') })])
    const reload = guest.reload()
    release()
    await reload
    const retry = guest.waitForRequest(req => req.method() === 'POST' && new URL(req.url()).pathname === '/api/orders')
    await guest.getByRole('button', { name: '같은 주문으로 다시 확인' }).click()
    const retried = await retry
    assert.deepEqual([retried.headers()['idempotency-key'], retried.postData()], original)
    await guest.getByText('003', { exact: true }).waitFor()
    assert.equal((await adminCall('orders')).items.length, 3)
    console.log('M3 PASS — offline recovery, rapid clicks, response loss and reload with identical key and body')

    await admin.getByRole('button', { name: '목록 새로고침' }).click()
    const third = admin.getByRole('article', { name: '003번 주문' })
    await third.getByRole('button', { name: '주문 취소' }).click()
    await third.getByLabel('취소 사유').fill('브라우저 테스트')
    await third.getByRole('button', { name: '취소 확인' }).click()
    await guest.getByText('주문 취소', { exact: true }).waitFor({ timeout: 5900 })
    const afterCancelled = reads.length
    await sleep(5250)
    assert.equal(reads.length, afterCancelled)
    const inventory = await adminCall('menus')
    assert.equal(inventory.items.find(item => item.name === menuNames[2]).remaining_quantity, 6)

    // The app still reads actual order details. Only payment status is overridden for this fixture.
    await guest.route('**/api/orders/*', async route => {
      const response = await route.fetch()
      const order = await response.json()
      await route.fulfill({ response, json: { ...order, payment_status: 'PAID' } })
    })
    await guest.goto(firstOrderUrl)
    await guest.getByText('결제 상태 · 결제 완료', { exact: true }).waitFor()
    const afterPaid = reads.length
    await sleep(5250)
    assert.equal(reads.length, afterPaid)
    console.log('M2 PASS — 15 s menus, 5 s orders, visibility event, unmount, completed unpaid, cancelled and paid fixture')

    await admin.getByRole('button', { name: '전체', exact: true }).click()
    await admin.getByRole('article', { name: '003번 주문' }).waitFor()
    await layout(admin)
    await admin.screenshot({ path: join(captures, 'operator-queue.png'), fullPage: true })

    const logout = await operator.request.post('/api/admin/logout', { headers: { Origin: base.origin } })
    assert.equal(logout.status(), 200)
    await admin.getByRole('button', { name: '목록 새로고침' }).click()
    await admin.waitForURL('**/admin/login')
    await admin.goto('/admin/business')
    await admin.waitForURL('**/admin/login')
    console.log('T09 browser PASS — direct route gate and reauthentication after server logout')
    console.log('Full browser ordering scenario PASS')
  } finally {
    await browser.close()
  }
}

main().catch(error => {
  console.error(error.message.replace(/\/orders\/[A-Za-z0-9_-]{22,}/g, '/orders/[redacted]'))
  process.exitCode = 1
})
