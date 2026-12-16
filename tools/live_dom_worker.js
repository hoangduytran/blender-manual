/* Multiplex Manual generation events across this origin's open pages. */
"use strict";

const subscribers = new Map();
let stream;
let published;
let unavailable = false;

function closeStream() {
    stream?.close();
    stream = null;
    published = null;
}

function unsubscribe(port) {
    subscribers.delete(port);
    port.close();
    if (!subscribers.size) {
        closeStream();
        unavailable = false;
    }
}

function fail() {
    closeStream();
    unavailable = true;
    for (const port of subscribers.keys()) port.postMessage({unavailable: true});
}

function notify(port, language) {
    const generation = published.get(language);
    port.postMessage(generation ? {generation} : {unavailable: true});
}

function connect() {
    if (stream || unavailable) return;
    if (typeof EventSource !== "function") {
        fail();
        return;
    }

    const source = new EventSource("/__manual_dom_events?lang=*");
    stream = source;
    source.addEventListener("generations", ({data}) => {
        if (stream !== source) return;
        try {
            const generations = JSON.parse(data)?.generations;
            if (!generations || typeof generations !== "object" || Array.isArray(generations)) {
                throw new Error("Invalid Manual generation map");
            }
            const entries = Object.entries(generations);
            if (entries.some(([, generation]) => typeof generation !== "string" || !generation)) {
                throw new Error("Invalid Manual generation");
            }
            const previous = published;
            published = new Map(entries);
            for (const [port, language] of subscribers) {
                if (!previous || previous.get(language) !== published.get(language)) notify(port, language);
            }
        } catch (error) {
            fail();
        }
    });
    source.addEventListener("error", () => {
        if (stream !== source) return;
        if (source.readyState === EventSource.CLOSED) fail();
        // Only replay a cached revision while its stream is connected.
        else published = null;
    });
}

self.addEventListener("connect", ({ports: [port]}) => {
    port.onmessage = ({data}) => {
        if (data?.unsubscribe) {
            unsubscribe(port);
        } else if (typeof data?.language === "string" && data.language) {
            subscribers.set(port, data.language);
            port.postMessage({ready: true});
            if (unavailable) port.postMessage({unavailable: true});
            else if (published) notify(port, data.language);
            else connect();
        }
    };
    port.onmessageerror = () => unsubscribe(port);
    port.addEventListener("close", () => unsubscribe(port));
});
