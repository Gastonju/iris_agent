// Lancé par tests/test_ai_relay.py (`node --test`). Groq est simulé, la clé est inventée.
import assert from "node:assert/strict";
import { afterEach, test } from "node:test";

import worker from "./worker.mjs";

const KEY = "gsk_" + "k".repeat(40);
const ADDRESS = "https://relay.example/openai/v1/chat/completions";
const ASKED = {
  model: "openai/gpt-oss-120b",
  messages: [{ role: "user", content: "Bonjour" }],
  max_completion_tokens: 4000,
  reasoning_effort: "low",
  include_reasoning: false,
  response_format: { type: "json_schema" },
};
const realFetch = globalThis.fetch;
afterEach(() => {
  globalThis.fetch = realFetch;
});

/** Remplace Groq. Rend la liste des demandes qu'il reçoit. */
function fakeGroq(answer) {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, ...options, body: JSON.parse(options.body) });
    return answer();
  };
  return calls;
}

function send(body, { success = true, url = ADDRESS, method = "POST", headers = {} } = {}) {
  const seen = [];
  const text = typeof body === "string" ? body : JSON.stringify(body);
  const request = new Request(url, {
    method,
    body: method === "GET" ? undefined : text,
    headers,
  });
  const limit = async ({ key }) => {
    seen.push(key);
    return { success };
  };
  return worker.fetch(request, { GROQ_API_KEY: KEY, LIMITER: { limit } }).then((answer) => {
    answer.visitors = seen;
    return answer;
  });
}

test("a request from Iris goes through, with the key added on the way", async () => {
  const calls = fakeGroq(() => Response.json({ choices: ["ok"] }));
  const answer = await send(ASKED, { headers: { Authorization: "Bearer iris" } });
  assert.equal(answer.status, 200);
  assert.deepEqual(await answer.json(), { choices: ["ok"] });
  assert.equal(calls.length, 1);
  assert.equal(calls[0].url, "https://api.groq.com/openai/v1/chat/completions");
  assert.equal(calls[0].headers.Authorization, `Bearer ${KEY}`);
  assert.deepEqual(calls[0].body, ASKED);
});

test("the key never comes back, whatever Groq answers", async () => {
  for (const status of [400, 401, 403, 413, 429, 500, 503]) {
    fakeGroq(() =>
      Response.json({ error: { message: `${KEY} of org_secret` } }, { status, headers: { "X-Key": KEY } }),
    );
    const answer = await send(ASKED);
    const everything = (await answer.text()) + JSON.stringify([...answer.headers]);
    assert.equal(answer.status, status);
    assert.ok(!everything.includes(KEY) && !everything.includes("org_secret"));
  }
});

test("the wait asked by Groq is passed on", async () => {
  fakeGroq(() => new Response("{}", { status: 429, headers: { "Retry-After": "17" } }));
  assert.equal((await send(ASKED)).headers.get("Retry-After"), "17");
});

test("anything Iris does not send is removed", async () => {
  const calls = fakeGroq(() => Response.json({}));
  await send({ ...ASKED, tools: [{ type: "browser_search" }], stream: true, service_tier: "flex" });
  assert.deepEqual(calls[0].body, ASKED);
});

const refused = {
  "another model": { ...ASKED, model: "openai/gpt-oss-20b" },
  "no model": { ...ASKED, model: undefined },
  "too long an answer": { ...ASKED, max_completion_tokens: 8001 },
  "no answer length": { ...ASKED, max_completion_tokens: undefined },
  "a length in words": { ...ASKED, max_completion_tokens: "4000" },
  "a negative length": { ...ASKED, max_completion_tokens: -1 },
  "no messages": { ...ASKED, messages: "Bonjour" },
  "too long a text": { ...ASKED, messages: [{ role: "user", content: "a".repeat(200_000) }] },
  "not JSON": "{",
  "nothing": "",
  "null": "null",
  "a number": "3",
};
for (const [name, body] of Object.entries(refused)) {
  test(`refused without asking Groq: ${name}`, async () => {
    const calls = fakeGroq(() => Response.json({}));
    assert.equal((await send(body)).status, 400);
    assert.equal(calls.length, 0);
  });
}

test("an announced huge text is refused without being read", async () => {
  const calls = fakeGroq(() => Response.json({}));
  const answer = await send(ASKED, { headers: { "Content-Length": "90000000" } });
  assert.equal(answer.status, 400);
  assert.equal(calls.length, 0);
});

test("another page or method does not exist", async () => {
  const calls = fakeGroq(() => Response.json({}));
  assert.equal((await send(ASKED, { url: "https://relay.example/openai/v1/models" })).status, 404);
  assert.equal((await send(ASKED, { url: "https://relay.example/" })).status, 404);
  assert.equal((await send("", { method: "GET" })).status, 404);
  assert.equal(calls.length, 0);
});

test("someone who asks too often waits, without costing anything", async () => {
  const calls = fakeGroq(() => Response.json({}));
  const answer = await send(ASKED, { success: false, headers: { "CF-Connecting-IP": "192.0.2.7" } });
  assert.equal(answer.status, 429);
  assert.equal(answer.headers.get("Retry-After"), "60");
  assert.deepEqual(answer.visitors, ["192.0.2.7"]);
  assert.equal(calls.length, 0);
});

test("Groq out of reach is an error, not a crash", async () => {
  globalThis.fetch = async () => {
    throw new TypeError(`fetch failed ${KEY}`);
  };
  const answer = await send(ASKED);
  assert.equal(answer.status, 502);
  assert.ok(!(await answer.text()).includes(KEY));
});
