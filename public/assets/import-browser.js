const panel = document.querySelector('#import-browser');
const screen = panel.querySelector('.import-browser-screen');
const status = panel.querySelector('[role="status"]');
const toggle = panel.querySelector('[data-connect]');
const fullscreen = panel.querySelector('[data-fullscreen]');
const form = panel.querySelector('[data-vnc-credentials]');
const fields = {
    username: form.querySelector('[data-vnc-username]'),
    password: form.querySelector('[data-vnc-password]'),
};
const sample = document.createElement('canvas');
sample.width = 64;
sample.height = 36;
const pixels = sample.getContext('2d', { willReadFrequently: true });
let session = null;
let reconnectTimer = null;
let reconnectAttempts = 0;
let leaving = false;
const retryDelays = [2000, 4000, 8000];

function cancelReconnect() {
    clearTimeout(reconnectTimer);
    reconnectTimer = null;
    reconnectAttempts = 0;
}

function scheduleReconnect(message) {
    if (leaving || reconnectAttempts >= retryDelays.length) {
        draw(message);
        return;
    }
    const delay = retryDelays[reconnectAttempts++];
    status.textContent = 'اتصال تصویر قطع شد؛ اتصال مجدد خودکار (' + reconnectAttempts + '/3)…';
    toggle.textContent = 'لغو اتصال مجدد';
    reconnectTimer = setTimeout(() => {
        reconnectTimer = null;
        if (!leaving && !session) connectViewer();
    }, delay);
}

function draw(message, ready = false) {
    status.textContent = message;
    toggle.textContent = session ? 'قطع اتصال' : 'اتصال به مرورگر';
    fullscreen.disabled = !ready;
}

function clearCredentials() {
    form.reset();
    form.hidden = true;
    for (const field of Object.values(fields)) {
        field.disabled = true;
        field.closest('label').hidden = true;
    }
}

function finish(current, message, disconnect = true) {
    if (session !== current) return;
    session = null;
    clearTimeout(current.deadline);
    clearInterval(current.frameTimer);
    clearCredentials();
    screen.hidden = true;
    screen.replaceChildren();
    toggle.disabled = false;
    draw(message);
    if (disconnect) current.client?.disconnect();
}

function startDeadline(current, delay, message) {
    clearTimeout(current.deadline);
    current.deadline = setTimeout(() => finish(current, message), delay);
}

function hasVisibleFrame() {
    const canvas = screen.querySelector('canvas');
    if (!pixels || !canvas?.width || !canvas.height) return false;
    try {
        pixels.clearRect(0, 0, sample.width, sample.height);
        pixels.drawImage(canvas, 0, 0, sample.width, sample.height);
        const { data } = pixels.getImageData(0, 0, sample.width, sample.height);
        for (let i = 0; i < data.length; i += 4) {
            if (data[i + 3] && (data[i] || data[i + 1] || data[i + 2])) return true;
        }
    } catch {
        return false;
    }
    return false;
}

form.addEventListener('submit', event => {
    event.preventDefault();
    const current = session;
    if (!current?.client || form.hidden) return;
    const values = Object.fromEntries(current.requested.map(type => [type, fields[type].value]));
    current.requested = [];
    clearCredentials();
    draw('در حال تأیید اعتبارنامه…');
    startDeadline(current, 15000, 'تأیید اعتبارنامه در مهلت مقرر انجام نشد.');
    try {
        current.client.sendCredentials(values);
    } catch {
        finish(current, 'تأیید اعتبارنامهٔ VNC انجام نشد.');
    }
});
form.querySelector('[data-vnc-cancel]').addEventListener('click', () => {
    if (session) finish(session, 'ورود به VNC لغو شد.');
    toggle.focus();
});

async function connectViewer() {
    if (session || leaving) return;

    const current = { connected: false, authRequested: false, connectedAt: 0 };
    session = current;
    startDeadline(current, 25000, 'اتصال در مهلت مقرر برقرار نشد.');
    draw('در حال اتصال…');
    try {
        const { default: RFB } = await import('/imports/browser/core/rfb.js');
        if (session !== current) return;
        const socket = new URL('/imports/browser/socket', location.href);
        socket.protocol = 'wss:';
        screen.hidden = false;
        const client = new RFB(screen, socket.href, { shared: true });
        current.client = client;
        client.scaleViewport = true;
        client.addEventListener('credentialsrequired', ({ detail }) => {
            if (session !== current) return;
            current.authRequested = true;
            const types = detail?.types;
            if (!Array.isArray(types) || !types.length ||
                types.some(type => type !== 'username' && type !== 'password')) {
                finish(current, 'روش احراز هویت VNC پشتیبانی نمی‌شود.');
                return;
            }
            clearCredentials();
            current.requested = types;
            for (const type of types) {
                fields[type].disabled = false;
                fields[type].closest('label').hidden = false;
            }
            form.hidden = false;
            draw('اعتبارنامهٔ VNC را وارد کنید.');
            fields[types[0]].focus();
            startDeadline(current, 60000, 'مهلت ورود اعتبارنامهٔ VNC پایان یافت.');
        });
        client.addEventListener('securityfailure', () => {
            finish(current, 'احراز هویت VNC ناموفق بود.');
        });
        client.addEventListener('connect', () => {
            if (session !== current) return;
            current.connected = true;
            current.connectedAt = performance.now();
            clearTimeout(current.deadline);
            clearCredentials();
            draw('اتصال برقرار شد؛ در انتظار تصویر…');
            let visible = null;
            const firstFrameDeadline = performance.now() + 2500;
            current.frameTimer = setInterval(() => {
                const painted = hasVisibleFrame();
                // Only a stable, actually painted session resets the retry
                // budget. Rapid connect/disconnect cycles remain bounded.
                if (painted && performance.now() - current.connectedAt >= 30000) reconnectAttempts = 0;
                if (painted === visible || (!painted && performance.now() < firstFrameDeadline)) return;
                visible = painted;
                draw(painted ? 'تصویر مرورگر آماده است' : 'اتصال برقرار است؛ تصویر خالی یا نامشخص است.', painted);
            }, 500);
        });
        client.addEventListener('disconnect', ({ detail }) => {
            if (session !== current) return;
            const message = 'اتصال برقرار نشد یا قطع شد. نشست مدیریت و سرویس مرورگر را بررسی کنید.';
            // Do not retry credential prompts, security failures, manual
            // disconnects, or an initial failed login. Never store credentials.
            const retry = !detail.clean && !current.authRequested &&
                (current.connected || reconnectAttempts > 0);
            finish(current, detail.clean ? 'قطع شده' : message, false);
            if (retry) scheduleReconnect(message);
        });
    } catch {
        finish(current, 'بارگیری مرورگر راه دور ممکن نشد.');
    }
}

toggle.addEventListener('click', () => {
    if (reconnectTimer !== null) {
        cancelReconnect();
        draw('اتصال مجدد لغو شد.');
        return;
    }
    if (session) {
        cancelReconnect();
        finish(session, 'قطع شده');
        return;
    }
    cancelReconnect();
    connectViewer();
});

fullscreen.addEventListener('click', async () => {
    try {
        if (document.fullscreenElement) {
            await document.exitFullscreen();
        } else {
            await screen.requestFullscreen();
        }
    } catch {
        status.textContent = 'نمایش تمام‌صفحه در دسترس نیست.';
    }
});
window.addEventListener('pagehide', () => {
    leaving = true;
    cancelReconnect();
    if (session) finish(session, 'قطع شده');
});
window.addEventListener('pageshow', event => {
    if (!event.persisted) return;
    leaving = false;
    if (panel.dataset.autoconnect === '1' && !session) connectViewer();
});

if (panel.dataset.autoconnect === '1') toggle.click();
