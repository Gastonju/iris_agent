// Relais entre Iris et Groq (Cloudflare Workers) : le seul endroit qui connaît la clé.
// Iris n'en contient aucune, donc personne ne peut la sortir de l'application.
//
// L'adresse du relais et son code d'accès se trouvent, eux, dans Iris. Le code arrête ceux qui
// parcourent les sites au hasard. Contre qui l'extrairait d'Iris, le relais ne laisse passer que
// ses demandes : deux modèles, taille limitée, tant par personne. Il ne garde ni texte ni réponse.

import { DurableObject } from "cloudflare:workers";

const GROQ_URL = "https://api.groq.com/openai/v1/chat/completions";
const PATH = "/openai/v1/chat/completions";
// Modèles d'Iris (shared/ai_models.py), et la taille de demande que chacun accepte : le second
// regarde les schémas d'un PDF, et trois images pèsent bien plus lourd qu'un texte.
const MAX_BODY_CHARS = new Map([
  ["openai/gpt-oss-120b", 200_000],
  ["qwen/qwen3.8-27b", 700_000],
]);
const MAX_ANY_BODY_CHARS = Math.max(...MAX_BODY_CHARS.values());
// Au-delà, Groq refuse de toute façon : c'est sa limite gratuite par minute.
const MAX_ANSWER_TOKENS = 8000;
const GROQ_TIMEOUT_MS = 60_000;
const MINUTE_S = 60;
// Groq donne 100 demandes par jour et par modèle, à toutes les personnes réunies.
const DAILY_REQUESTS_PER_PERSON = 50;
// Tout le reste est retiré : Groq facture à part certains outils, comme la recherche sur le web.
const ALLOWED_FIELDS = [
  "messages",
  "reasoning_effort",
  "include_reasoning",
  "response_format",
];

export default {
  async fetch(request, env) {
    // Sans le code, rien ne dit même qu'il y a un relais ici.
    const isAllowed =
      env.ACCESS_CODE && new URL(request.url).pathname === `/${env.ACCESS_CODE}${PATH}`;
    if (request.method !== "POST" || !isAllowed) {
      return refusal(404, "Not found.");
    }
    const person = connection(request.headers.get("CF-Connecting-IP") ?? "unknown");
    const { success } = await env.LIMITER.limit({ key: person });
    if (!success) {
      return refusal(429, "Too many requests.", MINUTE_S);
    }
    const body = await irisRequest(request);
    if (!body) {
      return refusal(400, "Not a request from Iris.");
    }
    const midnight = nextMidnight();
    const today = env.DAILY_COUNT.get(env.DAILY_COUNT.idFromName(`${midnight} ${person}`));
    if (!(await today.take(midnight))) {
      return refusal(429, "Daily limit reached.", Math.ceil((midnight - Date.now()) / 1000));
    }
    const answer = await askGroq(body, env.GROQ_API_KEY);
    if (answer.status === 429 || answer.status === 502) {
      // Groq n'a rien fait : cette demande ne compte pas.
      await today.giveBack();
    }
    return answer;
  },
};

/** Demandes d'une personne pendant une journée. Un objet par personne et par jour, effacé après. */
export class DailyCount extends DurableObject {
  async take(midnight) {
    const count = (await this.ctx.storage.get("count")) ?? 0;
    if (count >= DAILY_REQUESTS_PER_PERSON) {
      return false;
    }
    await this.ctx.storage.put("count", count + 1);
    if (count === 0) {
      await this.ctx.storage.setAlarm(midnight);
    }
    return true;
  }

  async giveBack() {
    const count = (await this.ctx.storage.get("count")) ?? 0;
    if (count > 0) {
      await this.ctx.storage.put("count", count - 1);
    }
  }

  async alarm() {
    await this.ctx.storage.deleteAll();
  }
}

/** Minuit, heure universelle : le compteur repart à zéro. */
function nextMidnight() {
  return new Date().setUTCHours(24, 0, 0, 0);
}

/**
 * Une box Internet, donc à peu près une personne. En IPv6, un ordinateur change souvent
 * d'adresse : seul le début, propre à la box, reste le même.
 */
function connection(address) {
  if (!address.includes(":")) {
    return address;
  }
  const start = address.split("::")[0].split(":").filter(Boolean);
  return [...start, "0", "0", "0", "0"].slice(0, 4).join(":");
}

/** Lit la demande et n'en garde que ce qu'Iris envoie. `null` si elle ne lui ressemble pas. */
async function irisRequest(request) {
  // Taille annoncée d'abord : inutile de lire un envoi énorme pour le refuser.
  if (Number(request.headers.get("Content-Length")) > MAX_ANY_BODY_CHARS) {
    return null;
  }
  const text = await request.text();
  if (text.length > MAX_ANY_BODY_CHARS) {
    return null;
  }
  let sent;
  try {
    sent = JSON.parse(text);
  } catch {
    return null;
  }
  const tokens = sent?.max_completion_tokens;
  const isFromIris =
    MAX_BODY_CHARS.has(sent?.model) &&
    text.length <= MAX_BODY_CHARS.get(sent.model) &&
    Array.isArray(sent.messages) &&
    Number.isInteger(tokens) &&
    tokens > 0 &&
    tokens <= MAX_ANSWER_TOKENS;
  if (!isFromIris) {
    return null;
  }
  const kept = ALLOWED_FIELDS.filter((name) => name in sent).map((name) => [name, sent[name]]);
  return { model: sent.model, max_completion_tokens: tokens, ...Object.fromEntries(kept) };
}

async function askGroq(body, key) {
  let answer;
  try {
    answer = await fetch(GROQ_URL, {
      method: "POST",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${key}` },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(GROQ_TIMEOUT_MS),
    });
  } catch {
    return refusal(502, "The AI cannot be reached.");
  }
  if (!answer.ok) {
    // Le message de Groq nomme le compte : seul le code repart.
    return refusal(answer.status, "The AI refused.", answer.headers.get("Retry-After"));
  }
  return new Response(answer.body, { headers: { "Content-Type": "application/json" } });
}

function refusal(status, message, retryAfter = null) {
  const headers = retryAfter ? { "Retry-After": String(retryAfter) } : {};
  return Response.json({ error: { message } }, { status, headers });
}
