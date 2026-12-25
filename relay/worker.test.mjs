// Lancé par tests/test_ai_relay.py (`node --test`). Groq est simulé, la clé est inventée.
import assert from "node:assert/strict";
import { register } from "node:module";
import { afterEach, test } from "node:test";

// Ce module n'existe que chez Cloudflare : on en donne ici la partie utile.
const cloudflare = "export class DurableObject { constructor(ctx) { this.ctx = ctx; } }";
const resolve = `export const resolve = (name, context, next) => name === "cloudflare:workers"
  ? { url: ${JSON.stringify(`data:text/javascript,${cloudflare}`)}, shortCircuit: true }
  : next(name, context);`;
register(`data:text/javascript,${encodeURIComponent(resolve)}`);
const { default: worker, DailyCount } = await import("./worker.mjs");

const KEY = "gsk_" + "k".repeat(40);
const CODE = "code-invente";
const ADDRESS = `https://relay.example/${CODE}/openai/v1/chat/completions`;
const ASKED = {
  model: "openai/gpt-oss-120b",
  messages: [{ role: "user", content: "Bonjour" }],
  max_completion_tokens: 4000,
  reasoning_effort: "low",
  include_reasoning: false,
  response_format: { type: "json_schema" },
};
const DAILY_LIMIT = 50;
const realFetch = globalThis.fetch;
let counts = new Map();
afterEach((context) => {
  globalThis.fetch = realFetch;
  counts = new Map();
  context.mock.timers.reset();
});

/** Les compteurs de Cloudflare, gardés en mémoire. */
const DAILY_COUNT = {
  idFromName: (name) => name,
  get(name) {
    if (!counts.has(name)) {
      const saved = new Map();
      const storage = {
        get: async (key) => saved.get(key),
        put: async (key, value) => void saved.set(key, value),
        setAlarm: async (time) => void saved.set("alarm", time),
        deleteAll: async () => saved.clear(),
      };
      counts.set(name, Object.assign(new DailyCount({ storage }), { saved }));
    }
    return counts.get(name);
  },
};
const from = (address) => ({ headers: { "CF-Connecting-IP": address } });

/** Remplace Groq. Rend la liste des demandes qu'il reçoit. */
function fakeGroq(answer) {
  const calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, ...options, body: JSON.parse(options.body) });
    return answer();
  };
  return calls;
}

function send(body, { success = true, url = ADDRESS, method = "POST", headers = {}, code = CODE } = {}) {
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
  const env = { GROQ_API_KEY: KEY, ACCESS_CODE: code, LIMITER: { limit }, DAILY_COUNT };
  return worker.fetch(request, env).then((answer) => {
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

/** Demande qui montre des images : `chars` caractères au total, ou presque. */
const showing = (chars, model = "qwen/qwen3.8-27b") => ({
  ...ASKED,
  model,
  messages: [
    {
      role: "user",
      content: [
        { type: "text", text: "Page 1 : La cellule" },
        { type: "image_url", image_url: { url: `data:image/jpeg;base64,${"A".repeat(chars)}` } },
      ],
    },
  ],
});

test("the diagrams of a PDF go through, to the model that can see", async () => {
  const calls = fakeGroq(() => Response.json({ choices: ["ok"] }));
  const asked = showing(650_000);
  assert.equal((await send(asked)).status, 200);
  assert.deepEqual(calls[0].body, asked);
});

const refused = {
  "pictures for the model that only reads": showing(650_000, "openai/gpt-oss-120b"),
  "too heavy pictures": showing(700_000),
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
  assert.equal((await send(ASKED, { url: ADDRESS.replace("chat/completions", "models") })).status, 404);
  assert.equal((await send(ASKED, { url: "https://relay.example/" })).status, 404);
  assert.equal((await send("", { method: "GET" })).status, 404);
  assert.equal(calls.length, 0);
});

test("without the right code, the relay does not even seem to exist", async () => {
  const calls = fakeGroq(() => Response.json({}));
  for (const start of ["", "/", "/wrong", `/${CODE}x`, `/${CODE.toUpperCase()}`, `/x/${CODE}`]) {
    const answer = await send(ASKED, { url: `https://relay.example${start}/openai/v1/chat/completions` });
    assert.equal(answer.status, 404);
    assert.deepEqual(answer.visitors, []);
  }
  assert.equal(calls.length + counts.size, 0);
});

test("a relay put online without its code lets nobody in", async () => {
  const calls = fakeGroq(() => Response.json({}));
  for (const code of [undefined, ""]) {
    for (const start of ["", "/", "/undefined"]) {
      const url = `https://relay.example${start}/openai/v1/chat/completions`;
      assert.equal((await send(ASKED, { url, code: code ?? null })).status, 404);
    }
  }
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

test("each person has a number of requests a day, and only for themselves", async () => {
  const calls = fakeGroq(() => Response.json({}));
  for (let i = 0; i < DAILY_LIMIT; i++) {
    assert.equal((await send(ASKED, from("192.0.2.7"))).status, 200);
  }
  const answer = await send(ASKED, from("192.0.2.7"));
  assert.equal(answer.status, 429);
  assert.equal(calls.length, DAILY_LIMIT);
  assert.equal((await send(ASKED, from("192.0.2.8"))).status, 200);
});

test("the count starts again at midnight, and nothing is kept", async (context) => {
  context.mock.timers.enable({ apis: ["Date"], now: Date.UTC(2026, 11, 31, 23, 59, 0) });
  fakeGroq(() => Response.json({}));
  for (let i = 0; i < DAILY_LIMIT; i++) {
    await send(ASKED, from("192.0.2.7"));
  }
  const answer = await send(ASKED, from("192.0.2.7"));
  assert.equal(answer.headers.get("Retry-After"), "60");
  const [yesterday] = counts.values();
  assert.equal(yesterday.saved.get("alarm"), Date.UTC(2027, 0, 1));
  context.mock.timers.setTime(Date.UTC(2027, 0, 1));
  assert.equal((await send(ASKED, from("192.0.2.7"))).status, 200);
  await yesterday.alarm();
  assert.equal(yesterday.saved.size, 0);
});

test("a request that Groq did not take is not counted", async () => {
  for (const answer of [() => new Response("{}", { status: 429 }), () => Promise.reject(new Error())]) {
    fakeGroq(answer);
    for (let i = 0; i <= DAILY_LIMIT; i++) {
      await send(ASKED, from("192.0.2.7"));
    }
  }
  assert.equal([...counts.values()][0].saved.get("count"), 0);
});

test("a refused request is not counted", async () => {
  fakeGroq(() => Response.json({}));
  await send({ ...ASKED, model: "other" });
  await send(ASKED, { success: false });
  assert.equal(counts.size, 0);
});

test("a computer that changes its IPv6 address is still the same person", async () => {
  fakeGroq(() => Response.json({}));
  const seen = [];
  for (const address of [
    "2001:db8:12:34:aaaa:bbbb:cccc:dddd",
    "2001:db8:12:34::1",
    "2001:db8:12:35::1",
    "2001:db8::1",
    "192.0.2.7",
  ]) {
    seen.push(...(await send(ASKED, from(address))).visitors);
  }
  assert.deepEqual(seen, [
    "2001:db8:12:34",
    "2001:db8:12:34",
    "2001:db8:12:35",
    "2001:db8:0:0",
    "192.0.2.7",
  ]);
  assert.equal(counts.size, 4);
});

test("Groq out of reach is an error, not a crash", async () => {
  globalThis.fetch = async () => {
    throw new TypeError(`fetch failed ${KEY}`);
  };
  const answer = await send(ASKED);
  assert.equal(answer.status, 502);
  assert.ok(!(await answer.text()).includes(KEY));
});
