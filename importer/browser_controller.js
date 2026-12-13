"use strict";

// Keep the browser and its download directory in one Playwright driver.
// The Unix socket is inside a mode-0700 directory owned by the coordinator.
const net = require("node:net");
const path = require("node:path");
const [driver, socketPath, endpoint] = process.argv.slice(2);
const load = name => require(path.join(driver, "lib", "server", name));
const { createPlaywright, DispatcherConnection, RootDispatcher, PlaywrightDispatcher } = load("index");
const { ProgressController } = load("progress");
const { PipeTransport } = load("utils/pipeTransport");

async function main() {
    const playwright = createPlaywright({ sdkLanguage: "python" });
    const chromium = playwright.chromium;
    const controller = new ProgressController({
        id: "importer-controller", type: "BrowserType", method: "connectOverCDP", log: [],
    });
    const browser = await controller.run(
        progress => chromium.connectOverCDP(progress, endpoint, {}), 10000);
    const clients = new Set();
    const pageOwners = new Map();
    const server = net.createServer(socket => {
        clients.add(socket);
        const connection = new DispatcherConnection();
        const root = new RootDispatcher(connection, async scope =>
            new PlaywrightDispatcher(scope, playwright, {
                preLaunchedBrowser: browser, sharedBrowser: true, denyLaunch: true,
            }));
        const transport = new PipeTransport(socket, socket);
        let ownedPage;
        const artifactOwners = new WeakMap();
        const pendingArtifacts = new WeakMap();
        const sendCreate = connection.sendCreate.bind(connection);
        const sendDispose = connection.sendDispose.bind(connection);
        const sendEvent = connection.sendEvent.bind(connection);
        // Playwright creates the artifact channel (including its local
        // filename) just before emitting the page download event. Delay
        // publishing the channel until the page owner has been established.
        connection.sendCreate = (parent, type, guid, initializer) => {
            if (type === "Artifact") {
                const artifact = connection._dispatcherByGuid.get(guid);
                pendingArtifacts.set(artifact, [parent, type, guid, initializer]);
                return;
            }
            sendCreate(parent, type, guid, initializer);
        };
        connection.sendDispose = (dispatcher, reason) => {
            if (dispatcher._type !== "Artifact" || artifactOwners.has(dispatcher))
                sendDispose(dispatcher, reason);
        };
        connection.sendEvent = (dispatcher, method, params) => {
            if (method === "download" && dispatcher._type === "Page") {
                const page = dispatcher._object;
                const artifact = params.artifact;
                const create = pendingArtifacts.get(artifact);
                pendingArtifacts.delete(artifact);
                if (!ownedPage || (page !== ownedPage && page.opener() !== ownedPage))
                    return;
                if (create) {
                    sendCreate(...create);
                    artifactOwners.set(artifact, ownedPage);
                }
                if (artifactOwners.get(artifact) !== ownedPage) return;
            }
            sendEvent(dispatcher, method, params);
        };
        function send(message) {
            if (!socket.destroyed) {
                transport.send(JSON.stringify(message, (_, value) =>
                    typeof value === "string" ? value.toWellFormed() : value));
            }
        }
        transport.onmessage = data => {
            if (socket.destroyed) return;
            const message = JSON.parse(data);
            const dispatcher = connection._dispatcherByGuid.get(message.guid);
            if (message.method === "claimDownloadPage") {
                const page = dispatcher?._type === "Page" ? dispatcher._object : undefined;
                const owner = pageOwners.get(page);
                const claimed = !!page && !page.isClosedOrClosingOrCrashed() && (!owner || owner === socket);
                if (claimed) {
                    pageOwners.delete(ownedPage);
                    ownedPage = page;
                    pageOwners.set(page, socket);
                }
                send({ claimedDownloadPage: claimed });
                return;
            }
            if (dispatcher?._type === "Artifact" && (!ownedPage || artifactOwners.get(dispatcher) !== ownedPage)) {
                send({ id: message.id, error: { error: { name: "Error", message: "Artifact owner unconfirmed" } } });
                return;
            }
            void connection.dispatch(message);
        };
        connection.onmessage = send;
        socket.on("error", () => socket.destroy());
        transport.onclose = async () => {
            clients.delete(socket);
            pageOwners.delete(ownedPage);
            await root.stopPendingOperations(new Error("Importer client disconnected"));
            root._dispose();
        };
    });
    let stopping = false;
    async function shutdown() {
        if (stopping) return;
        stopping = true;
        server.close();
        for (const client of clients) client.destroy();
        // For an attached Chromium, close detaches the transport and removes
        // this driver's artifacts. It leaves Chromium and its profile running.
        await browser.close({ reason: "Importer controller stopped" });
        process.exit(0);
    }
    browser.once("disconnected", () => void shutdown());
    process.stdin.resume();
    process.stdin.once("end", () => void shutdown());
    server.on("error", error => { throw error; });
    server.listen(socketPath);
}

main().catch(error => {
    console.error("Browser controller startup failed:", error.name);
    process.exit(1);
});
