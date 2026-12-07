const panel = document.querySelector('#import-browser');
const screen = panel.querySelector('.import-browser-screen');
const status = panel.querySelector('[role="status"]');
const toggle = panel.querySelector('[data-connect]');
const fullscreen = panel.querySelector('[data-fullscreen]');
let client = null;
let connectionTimeout;

function draw(message, connected = false) {
    status.textContent = message;
    toggle.textContent = client ? 'قطع اتصال' : 'اتصال به مرورگر';
    fullscreen.disabled = !connected;
}

toggle.addEventListener('click', async () => {
    if (client) {
        toggle.disabled = true;
        draw('در حال قطع اتصال…');
        client.disconnect();
        return;
    }
    toggle.disabled = true;
    screen.hidden = false;
    draw('در حال اتصال…');
    try {
        const { default: RFB } = await import('/imports/browser/core/rfb.js');
        const socket = new URL('/imports/browser/socket', location.href);
        socket.protocol = 'wss:';
        client = new RFB(screen, socket.href, { shared: true });
        client.scaleViewport = true;
        client.addEventListener('connect', () => {
            clearTimeout(connectionTimeout);
            draw('متصل', true);
        });
        let timedOut = false;
        connectionTimeout = setTimeout(() => {
            timedOut = true;
            client.disconnect();
        }, 15000);
        client.addEventListener('disconnect', ({ detail }) => {
            clearTimeout(connectionTimeout);
            client = null;
            screen.hidden = true;
            toggle.disabled = false;
            draw(detail.clean && !timedOut ? 'قطع شده' : 'اتصال برقرار نشد یا قطع شد. نشست مدیریت و سرویس مرورگر را بررسی کنید.');
        });
        draw('در حال اتصال…');
    } catch {
        client = null;
        screen.hidden = true;
        draw('بارگیری مرورگر راه دور ممکن نشد.');
    } finally {
        toggle.disabled = false;
    }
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
window.addEventListener('pagehide', () => client?.disconnect());

if(panel.dataset.autoconnect==='1')toggle.click();
