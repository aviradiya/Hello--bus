const { chromium } = require('playwright');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({ headless: true });
  try {
    const context = await browser.newContext();
    await context.addInitScript(() => {
      sessionStorage.setItem('hello_bus_booking_v1', JSON.stringify({
        bookingId: '11111111-1111-4111-8111-111111111111',
        bookingToken: 'T'.repeat(48),
        trip: {
          trip_id: 42,
          operator_gu: 'ડેમો ટ્રાવેલ્સ',
          operator_en: 'Demo Travels',
          bus_type: 'ac_sleeper',
          departs_at: '2027-01-10T20:00:00+05:30',
          arrives_at: '2027-01-11T06:00:00+05:30'
        },
        date: '2027-01-10',
        picked: ['L1'],
        name: 'Test Passenger',
        phone: '9999999999',
        mode: 'city',
        city: 'rajkot',
        dir: 'out',
        boardId: 1,
        dropId: 2,
        demo: false
      }));
    });
    const page = await context.newPage();
    let statusCalls = 0;
    await page.route('http://localhost:8000/**', async route => {
      const url = new URL(route.request().url());
      if (url.pathname === '/cities') {
        return route.fulfill({ status: 503, contentType: 'application/json', body: '{"detail":"cities temporarily unavailable"}' });
      }
      if (url.pathname.endsWith('/status')) {
        statusCalls++;
        assert.equal(route.request().headers()['x-booking-token'], 'T'.repeat(48));
        return route.fulfill({
          status: 200, contentType: 'application/json',
          body: JSON.stringify({ status: 'confirmed', pnr: 'HB-TEST-2027', amount: 700, seat_nos: ['L1'] })
        });
      }
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not mocked"}' });
    });
    await page.goto('http://127.0.0.1:8080', { waitUntil: 'networkidle' });
    await page.getByText('HB-TEST-2027').waitFor({ timeout: 10000 });
    assert.equal(statusCalls, 1, 'booking status should be requested even when /cities fails');
    await page.reload({ waitUntil: 'networkidle' });
    await page.getByText('HB-TEST-2027').waitFor({ timeout: 10000 });
    assert.equal(statusCalls, 2, 'refresh should recover the same ticket');
    await page.getByText('Test Passenger').waitFor();
    console.log('PASS: booking ticket restored on initial load and refresh despite /cities API failure');

    const pendingContext = await browser.newContext();
    await pendingContext.addInitScript(() => {
      sessionStorage.setItem('hello_bus_booking_v1', JSON.stringify({
        bookingId: '22222222-2222-4222-8222-222222222222',
        bookingToken: 'P'.repeat(48),
        trip: {
          trip_id: 43,
          operator_gu: 'ડેમો ટ્રાવેલ્સ',
          operator_en: 'Demo Travels',
          bus_type: 'ac_sleeper',
          departs_at: '2027-01-10T20:00:00+05:30',
          arrives_at: '2027-01-11T06:00:00+05:30'
        },
        date: '2027-01-10',
        picked: ['L2'],
        name: 'Pending Passenger',
        phone: '8888888888',
        mode: 'city',
        city: 'rajkot',
        dir: 'out',
        boardId: 1,
        dropId: 2,
        demo: false
      }));
    });
    const pendingPage = await pendingContext.newPage();
    const protectedCalls = [];
    await pendingPage.route('http://localhost:8000/**', async route => {
      const url = new URL(route.request().url());
      const token = route.request().headers()['x-booking-token'];
      if (url.pathname === '/cities') {
        return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      }
      if (url.pathname.endsWith('/status')) {
        protectedCalls.push('status');
        assert.equal(token, 'P'.repeat(48));
        return route.fulfill({ status: 200, contentType: 'application/json', body: '{"status":"pending"}' });
      }
      if (url.pathname.endsWith('/pay-info')) {
        protectedCalls.push('pay-info');
        assert.equal(token, 'P'.repeat(48));
        return route.fulfill({
          status: 200, contentType: 'application/json',
          body: JSON.stringify({ amount: 700, upi_id: 'hello@test', reference: 'HB-PENDING-1', upi_link: 'upi://pay?pa=hello%40test&am=700' })
        });
      }
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not mocked"}' });
    });
    await pendingPage.goto('http://127.0.0.1:8080', { waitUntil: 'networkidle' });
    await pendingPage.getByText('hello@test').waitFor({ timeout: 10000 });
    assert.deepEqual(protectedCalls, ['status', 'pay-info']);
    console.log('PASS: pending booking returns to payment screen with booking token on both protected requests');
    await pendingContext.close();

    const invalidContext = await browser.newContext();
    await invalidContext.addInitScript(() => {
      sessionStorage.setItem('hello_bus_booking_v1', JSON.stringify({
        bookingId: '33333333-3333-4333-8333-333333333333',
        bookingToken: 'X'.repeat(48),
        trip: { trip_id: 44, operator_gu: 'ડેમો', operator_en: 'Demo', bus_type: 'ac_sleeper', departs_at: '2027-01-10T20:00:00+05:30', arrives_at: '2027-01-11T06:00:00+05:30' },
        date: '2027-01-10', picked: ['L3'], name: 'Invalid Passenger', phone: '7777777777',
        mode: 'city', city: 'rajkot', dir: 'out', boardId: 1, dropId: 2, demo: false
      }));
    });
    const invalidPage = await invalidContext.newPage();
    await invalidPage.route('http://localhost:8000/**', async route => {
      const url = new URL(route.request().url());
      if (url.pathname === '/cities') return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      if (url.pathname.endsWith('/status')) return route.fulfill({ status: 403, contentType: 'application/json', body: '{"detail":"Invalid booking token"}' });
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not mocked"}' });
    });
    await invalidPage.goto('http://127.0.0.1:8080', { waitUntil: 'networkidle' });
    await invalidPage.getByText('બુકિંગ સત્ર અમાન્ય અથવા ઉપલબ્ધ નથી. કૃપા કરીને નવી બુકિંગ કરો.').waitFor({ timeout: 10000 });
    assert.equal(await invalidPage.evaluate(() => sessionStorage.getItem('hello_bus_booking_v1')), null);
    console.log('PASS: invalid booking token clears stale recovery session and asks for a new booking');
    await invalidContext.close();

    const expiredContext = await browser.newContext();
    await expiredContext.addInitScript(() => {
      sessionStorage.setItem('hello_bus_booking_v1', JSON.stringify({
        bookingId: '44444444-4444-4444-8444-444444444444',
        bookingToken: 'E'.repeat(48),
        trip: { trip_id: 45, operator_gu: 'ડેમો', operator_en: 'Demo', bus_type: 'ac_sleeper', departs_at: '2027-01-10T20:00:00+05:30', arrives_at: '2027-01-11T06:00:00+05:30' },
        date: '2027-01-10', picked: ['L4'], name: 'Expired Passenger', phone: '6666666666',
        mode: 'city', city: 'rajkot', dir: 'out', boardId: 1, dropId: 2, demo: false
      }));
    });
    const expiredPage = await expiredContext.newPage();
    await expiredPage.route('http://localhost:8000/**', async route => {
      const url = new URL(route.request().url());
      if (url.pathname === '/cities') return route.fulfill({ status: 200, contentType: 'application/json', body: '[]' });
      if (url.pathname.endsWith('/status')) return route.fulfill({ status: 200, contentType: 'application/json', body: '{"status":"expired"}' });
      return route.fulfill({ status: 404, contentType: 'application/json', body: '{"detail":"not mocked"}' });
    });
    await expiredPage.goto('http://127.0.0.1:8080', { waitUntil: 'networkidle' });
    await expiredPage.getByText('આ બુકિંગની સમયમર્યાદા પૂરી થઈ ગઈ છે. નવી બુકિંગ કરો.').waitFor({ timeout: 10000 });
    assert.equal(await expiredPage.evaluate(() => sessionStorage.getItem('hello_bus_booking_v1')), null);
    console.log('PASS: expired booking clears saved session and shows expiry message');
    await expiredContext.close();
  } finally {
    await browser.close();
  }
})().catch(err => { console.error(err); process.exit(1); });
