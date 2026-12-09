"""StudyRoom: browser-based system tests with a separate SQLite DB per case."""
from contextlib import closing
from datetime import datetime
from pathlib import Path
from secrets import token_hex
from threading import Thread
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from playwright.sync_api import expect
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.serving import make_server

from app import create_app
from app.database import connect_database
from app.services.booking_service import LOCAL_ZONE

ROOT = Path(__file__).resolve().parents[2]
SHOTS = ROOT / 'evidence/screenshots/system'
DAY = '2030-01-15'
PASSWORD = 'StudyRoom-test-only-2030!'


@pytest.fixture
def live_site(tmp_path):
    database = tmp_path / 'system.db'
    clock = {'now': datetime(2030, 1, 15, 8, 0, tzinfo=LOCAL_ZONE)}
    application = create_app({
        'TESTING': True,
        'SECRET_KEY': token_hex(32),
        'DATABASE': str(database),
        'SESSION_COOKIE_SECURE': False,
        'BOOKING_CLOCK': lambda: clock['now'],
    })
    assert Path(application.config['DATABASE']).resolve() == database.resolve()
    password_hash = generate_password_hash(PASSWORD)
    with closing(connect_database(database)) as db:
        db.executemany(
            'INSERT INTO users (id, username, display_name, password_hash, role) '
            'VALUES (?, ?, ?, ?, ?)',
            [(1, 'student1', 'Оюутан нэг', password_hash, 'student'),
             (2, 'student2', 'Оюутан хоёр', password_hash, 'student'),
             (3, 'admin', 'Тестийн админ', password_hash, 'admin')],
        )
        db.executemany(
            'INSERT INTO rooms (id, name, capacity, is_active) VALUES (?, ?, ?, ?)',
            [(1, 'A-101', 4, 1), (2, 'A-102', 8, 0), (3, 'B-201', 6, 1)],
        )
    # Port 0 lets the OS select an unused port; bind only to loopback.
    server = make_server('127.0.0.1', 0, application, threaded=True)
    worker = Thread(target=server.serve_forever, daemon=True)
    worker.start()
    try:
        yield SimpleNamespace(url=f'http://127.0.0.1:{server.server_port}',
                              database=database, clock=clock)
    finally:
        server.shutdown()
        worker.join(timeout=5)
        server.server_close()


def browser_page(new_context):
    # pytest-playwright owns these contexts and closes them after each case.
    return new_context(viewport={'width': 1440, 'height': 900}).new_page()


def rows(site, sql, args=()):
    with closing(connect_database(site.database)) as db:
        return [dict(row) for row in db.execute(sql, args).fetchall()]


def bookings(site):
    return rows(site, 'SELECT * FROM bookings ORDER BY id')


def post_click(page, button, path, status):
    with page.expect_response(lambda response:
            urlsplit(response.url).path == path
            and response.request.method == 'POST') as info:
        button.click()
    assert info.value.status == status, (path, info.value.status)
    page.wait_for_load_state('domcontentloaded')


def login(page, site, username, password=PASSWORD, status=302):
    assert page.goto(site.url + '/login').status == 200
    page.locator('#username').fill(username)
    page.locator('#password').fill(password)
    post_click(page, page.get_by_role('button', name='Нэвтрэх', exact=True),
               '/login', status)
    if status == 302:
        expect(page).to_have_url(site.url + '/dashboard')
        expect(page.get_by_role('button', name='Гарах', exact=True)).to_be_visible()
    else:
        expect(page).to_have_url(site.url + '/login')


def search(page, site, start='09:00', end='10:00', attendees=1):
    assert page.goto(site.url + '/rooms').status == 200
    page.locator('#date').fill(DAY)
    page.locator('#start').fill(start)
    page.locator('#end').fill(end)
    page.locator('#attendees').fill(str(attendees))
    with page.expect_response(lambda response:
            urlsplit(response.url).path == '/rooms'
            and response.request.method == 'GET') as info:
        page.get_by_role('button', name='Хайх', exact=True).click()
    assert info.value.status == 200
    expect(page.get_by_role('heading', name='Сургалтын өрөө', exact=True)).to_be_visible()
    expect(page.locator('#attendees')).to_have_value(str(attendees))


def submit_booking(page, room_id=1, status=303):
    card = page.locator(f'#room-{room_id}')
    post_click(page, card.get_by_role('button', name='Захиалах', exact=True),
               f'/rooms/{room_id}/book', status)


def create_booking(page, site, room_id=1):
    search(page, site)
    submit_booking(page, room_id)
    expect(page).to_have_url(site.url + '/bookings')
    expect(page.get_by_role('status')).to_contain_text('амжилттай үүслээ')


def check_status(page, booking_id, status, admin=False):
    prefix = 'admin-booking' if admin else 'booking'
    row = page.locator(f'#{prefix}-{booking_id}')
    expect(row.locator(f'.status.{status}')).to_be_visible()
    return row


def screenshot(page, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    page.screenshot(path=str(SHOTS / name), full_page=True, animations='disabled')


def test_SYS_01_registration_login_booking(live_site, new_context):
    site = live_site
    page = browser_page(new_context)
    assert page.goto(site.url + '/register').status == 200
    page.locator('#display_name').fill('Туршилтын оюутан')
    page.locator('#username').fill('newstudent')
    page.locator('#password').fill(PASSWORD)
    post_click(page, page.get_by_role('button', name='Бүртгүүлэх', exact=True),
               '/register', 302)
    expect(page).to_have_url(site.url + '/login')
    expect(page.get_by_role('status')).to_contain_text('Бүртгэл амжилттай')
    user, = rows(site, 'SELECT * FROM users WHERE username = ?', ('newstudent',))
    assert user['role'] == 'student'
    assert user['password_hash'] != PASSWORD
    assert check_password_hash(user['password_hash'], PASSWORD)
    login(page, site, 'newstudent')
    expect(page.get_by_role('heading', name='Сайн байна уу, Туршилтын оюутан!')).to_be_visible()
    # Search with capacity filtering, then book as a group of five.
    search(page, site, attendees=5)
    expect(page.locator('#room-1')).to_have_count(0)
    expect(page.locator('#room-2')).to_have_count(0)
    expect(page.locator('#room-3')).to_contain_text('6 хүний багтаамжтай')
    expect(page.locator('#room-3 .status')).to_have_text('Сул')
    expect(page.locator('#kind-3')).to_have_value('group')
    expect(page.locator('#people-3')).to_have_value('5')
    submit_booking(page, 3)
    expect(page).to_have_url(site.url + '/bookings')
    expect(page.get_by_role('status')).to_contain_text('амжилттай үүслээ')
    booking, = bookings(site)
    assert (booking['user_id'], booking['room_id'], booking['booking_date'],
            booking['start_minute'], booking['end_minute'], booking['booking_type'],
            booking['attendees'], booking['status']) == (
                user['id'], 3, DAY, 540, 600, 'group', 5, 'pending')
    expect(check_status(page, booking['id'], 'pending')).to_contain_text('B-201')
    screenshot(page, '017_successful_booking.png')


def test_SYS_02_conflicting_booking(live_site, new_context):
    site = live_site
    first, second = browser_page(new_context), browser_page(new_context)
    login(first, site, 'student1')
    login(second, site, 'student2')
    # Both users open the available slot before either submits the form.
    search(first, site)
    search(second, site)
    submit_booking(first)
    expect(first).to_have_url(site.url + '/bookings')
    submit_booking(second, status=409)
    expect(second.get_by_role('heading', name='Анхааруулга')).to_be_visible()
    expect(second.get_by_text('Сонгосон цаг захиалгатай байна. Өөр цаг сонгоно уу.', exact=True)).to_be_visible()
    booking, = bookings(site)
    assert (booking['user_id'], booking['room_id'], booking['status']) == (1, 1, 'pending')
    screenshot(second, '018_booking_conflict.png')
    search(second, site)
    expect(second.locator('#room-1 .status')).to_have_text('Захиалгатай')
    expect(second.locator('#room-1 form')).to_have_count(0)


def test_SYS_03_approve_and_complete(live_site, new_context):
    site = live_site
    student, admin = browser_page(new_context), browser_page(new_context)
    login(student, site, 'student1')
    create_booking(student, site)
    booking, = bookings(site)
    bid = booking['id']
    login(admin, site, 'admin')
    assert admin.goto(site.url + '/admin').status == 200
    row = check_status(admin, bid, 'pending', admin=True)
    post_click(admin, row.get_by_role('button', name='Батлах', exact=True),
               f'/admin/bookings/{bid}/approve', 303)
    expect(admin).to_have_url(site.url + '/admin')
    row = check_status(admin, bid, 'approved', admin=True)
    expect(row.get_by_role('button', name='Дуусгах', exact=True)).to_have_count(0)
    assert student.reload().status == 200
    check_status(student, bid, 'approved')
    assert bookings(site)[0]['status'] == 'approved'
    screenshot(admin, '019_admin_approval.png')
    # Advance only the injected test clock, then complete the booking.
    site.clock['now'] = datetime(2030, 1, 15, 10, 0, tzinfo=LOCAL_ZONE)
    assert admin.reload().status == 200
    row = check_status(admin, bid, 'approved', admin=True)
    post_click(admin, row.get_by_role('button', name='Дуусгах', exact=True),
               f'/admin/bookings/{bid}/complete', 303)
    check_status(admin, bid, 'completed', admin=True)
    assert student.reload().status == 200
    check_status(student, bid, 'completed')
    assert bookings(site)[0]['status'] == 'completed'


def test_SYS_04_cancel_booking(live_site, new_context):
    site = live_site
    page = browser_page(new_context)
    login(page, site, 'student1')
    create_booking(page, site)
    booking, = bookings(site)
    bid = booking['id']
    row = check_status(page, bid, 'pending')
    post_click(page, row.get_by_role('button', name='Цуцлах', exact=True),
               f'/bookings/{bid}/cancel', 303)
    row = check_status(page, bid, 'cancelled')
    expect(row.get_by_role('button', name='Цуцлах', exact=True)).to_have_count(0)
    assert bookings(site)[0]['status'] == 'cancelled'
    search(page, site)
    expect(page.locator('#room-1 .status')).to_have_text('Сул')


def test_SYS_05_reject_and_reuse_slot(live_site, new_context):
    site = live_site
    first, admin, second = [browser_page(new_context) for _ in range(3)]
    login(first, site, 'student1')
    create_booking(first, site)
    original, = bookings(site)
    bid = original['id']
    login(admin, site, 'admin')
    assert admin.goto(site.url + '/admin').status == 200
    row = check_status(admin, bid, 'pending', admin=True)
    post_click(admin, row.get_by_role('button', name='Татгалзах', exact=True),
               f'/admin/bookings/{bid}/reject', 303)
    check_status(admin, bid, 'rejected', admin=True)
    assert first.reload().status == 200
    check_status(first, bid, 'rejected')
    login(second, site, 'student2')
    create_booking(second, site)
    original, replacement = bookings(site)
    assert (original['status'], replacement['status']) == ('rejected', 'pending')
    assert (replacement['user_id'], replacement['room_id'], replacement['booking_date'],
            replacement['start_minute'], replacement['end_minute']) == (2, 1, DAY, 540, 600)
    check_status(second, replacement['id'], 'pending')
    expect(second.locator(f'#booking-{bid}')).to_have_count(0)


def test_SYS_06_invalid_duration(live_site, new_context):
    site = live_site
    page = browser_page(new_context)
    login(page, site, 'student1')
    search(page, site, end='09:29')
    submit_booking(page, status=400)
    expect(page.get_by_role('heading', name='Анхааруулга')).to_be_visible()
    expect(page.get_by_text('Захиалгын хугацааг тохируулна уу.', exact=True)).to_be_visible()
    assert bookings(site) == []


def test_SYS_07_invalid_login(live_site, new_context):
    site = live_site
    page = browser_page(new_context)
    login(page, site, 'student1', password='incorrect-test-password', status=401)
    expect(page.get_by_role('alert')).to_contain_text('Хэрэглэгчийн нэр эсвэл нууц үг буруу байна.')
    expect(page.get_by_role('button', name='Гарах', exact=True)).to_have_count(0)
    page.goto(site.url + '/dashboard')
    expect(page).to_have_url(site.url + '/login')


def test_SYS_08_access_control(live_site, new_context):
    site = live_site
    anonymous, student = browser_page(new_context), browser_page(new_context)
    with anonymous.expect_response(lambda response:
            urlsplit(response.url).path == '/rooms'
            and response.request.method == 'GET') as info:
        anonymous.goto(site.url + '/rooms')
    assert info.value.status == 302
    expect(anonymous).to_have_url(site.url + '/login')
    login(student, site, 'student1')
    expect(student.get_by_role('link', name='Удирдлага', exact=True)).to_have_count(0)
    assert student.goto(site.url + '/admin').status == 403
    expect(student.get_by_text('Энэ хэсэгт хандах эрх хүрэлцэхгүй байна.', exact=True)).to_be_visible()
    expect(student.locator('#new-name')).to_have_count(0)
    assert bookings(site) == []


def test_SYS_09_room_management(live_site, new_context):
    site = live_site
    admin, student = browser_page(new_context), browser_page(new_context)
    login(admin, site, 'admin')
    assert admin.goto(site.url + '/admin').status == 200
    admin.locator('#new-name').fill('C-301')
    admin.locator('#new-capacity').fill('6')
    post_click(admin, admin.get_by_role('button', name='Өрөө нэмэх', exact=True),
               '/admin/rooms/create', 303)
    room, = rows(site, 'SELECT * FROM rooms WHERE name = ?', ('C-301',))
    rid = room['id']
    assert (room['capacity'], room['is_active']) == (6, 1)
    expect(admin.locator(f'#admin-room-{rid} .status')).to_have_text('Идэвхтэй')
    login(student, site, 'student1')
    search(student, site, attendees=5)
    expect(student.locator(f'#room-{rid}')).to_be_visible()
    card = admin.locator(f'#admin-room-{rid}')
    card.locator('select[name=is_active]').select_option('0')
    post_click(admin, card.get_by_role('button', name='Хадгалах', exact=True),
               f'/admin/rooms/{rid}/update', 303)
    expect(admin.locator(f'#admin-room-{rid} .status')).to_have_text('Идэвхгүй')
    assert rows(site, 'SELECT is_active FROM rooms WHERE id = ?', (rid,))[0]['is_active'] == 0
    assert student.reload().status == 200
    expect(student.locator(f'#room-{rid}')).to_have_count(0)


def test_SYS_10_logout(live_site, new_context):
    site = live_site
    page = browser_page(new_context)
    login(page, site, 'student1')
    post_click(page, page.get_by_role('button', name='Гарах', exact=True), '/logout', 302)
    expect(page).to_have_url(site.url + '/login')
    expect(page.get_by_role('button', name='Гарах', exact=True)).to_have_count(0)
    with page.expect_response(lambda response:
            urlsplit(response.url).path == '/bookings'
            and response.request.method == 'GET') as info:
        page.goto(site.url + '/bookings')
    assert info.value.status == 302
    expect(page).to_have_url(site.url + '/login')


# NFR-08 responsive scenario
@pytest.mark.parametrize('width,height', [
    pytest.param(360, 800, id='UI-01'),
    pytest.param(1440, 900, id='UI-02'),
])
def test_UI_registration_to_booking(live_site, new_context, width, height):
    import json
    site = live_site
    page = new_context(viewport={'width': width, 'height': height},
                       device_scale_factor=1,
                       is_mobile=(width == 360),
                       has_touch=(width == 360)).new_page()
    measurements = []

    def measure(stage):
        page.wait_for_load_state('load')
        data = page.evaluate('''() => ({
            viewport: window.innerWidth,
            rootWidth: document.documentElement.clientWidth,
            documentWidth: Math.max(document.documentElement.scrollWidth,
                                    document.body.scrollWidth),
            language: document.documentElement.lang
        })''')
        overflow = max(0, data['documentWidth'] - data['rootWidth'])
        data.update(stage=stage, expectedWidth=width, overflow=overflow)
        print('UI measurement:', json.dumps(data, ensure_ascii=False))
        measurements.append(data)
        assert data['viewport'] == width, data
        assert 0 < data['rootWidth'] <= width, data
        assert overflow <= 1, data
        assert data['language'] == 'mn', data

    assert page.goto(site.url + '/register').status == 200
    expect(page.get_by_role('heading', name='Бүртгэл үүсгэх')).to_be_visible()
    measure('register')
    page.get_by_label('Таны нэр', exact=True).fill('Дэлгэцийн тест')
    page.get_by_label('Хэрэглэгчийн нэр', exact=True).fill('viewportstudent')
    page.keyboard.press('Tab')
    expect(page.locator('#password')).to_be_focused()
    page.keyboard.type(PASSWORD)
    post_click(page, page.get_by_role('button', name='Бүртгүүлэх', exact=True),
               '/register', 302)
    expect(page).to_have_url(site.url + '/login')
    expect(page.get_by_role('status')).to_contain_text('Бүртгэл амжилттай')
    measure('login')
    login(page, site, 'viewportstudent')
    expect(page.get_by_role('heading', name='Сайн байна уу, Дэлгэцийн тест!')).to_be_visible()
    measure('dashboard')
    page.locator('nav').get_by_role('link', name='Өрөө хайх', exact=True).click()
    expect(page).to_have_url(site.url + '/rooms')
    search(page, site, attendees=1)
    expect(page.locator('#room-1 .status')).to_have_text('Сул')
    expect(page.locator('#room-3 .status')).to_have_text('Сул')
    expect(page.locator('#room-2')).to_have_count(0)
    measure('rooms')
    page.evaluate('window.scrollTo(0, 0)')
    picture = page.screenshot(full_page=True, animations='disabled')
    submit_booking(page, room_id=1)
    expect(page).to_have_url(site.url + '/bookings')
    expect(page.get_by_role('status')).to_contain_text('амжилттай үүслээ')
    booking, = bookings(site)
    user, = rows(site, 'SELECT id FROM users WHERE username = ?', ('viewportstudent',))
    assert (booking['user_id'], booking['room_id'], booking['booking_date'],
            booking['start_minute'], booking['end_minute'], booking['booking_type'],
            booking['attendees'], booking['status']) == (
                user['id'], 1, DAY, 540, 600, 'individual', 1, 'pending')
    check_status(page, booking['id'], 'pending')
    measure('bookings')
    SHOTS.mkdir(parents=True, exist_ok=True)
    name = '020_responsive_360.png' if width == 360 else '021_responsive_1440.png'
    (SHOTS / name).write_bytes(picture)
    out = ROOT / 'evidence/responsive'
    out.mkdir(parents=True, exist_ok=True)
    (out / f'viewport_{width}.json').write_text(json.dumps({
        'test_id': 'UI-01' if width == 360 else 'UI-02',
        'width': width, 'height': height, 'pages': measurements,
        'booking_status': booking['status'], 'result': 'PASS',
        'screenshot': name,
    }, ensure_ascii=False, indent=2), encoding='utf-8')
