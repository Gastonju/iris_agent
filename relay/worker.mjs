// Relais entre Iris et Groq (Cloudflare Workers) : le seul endroit qui connaît la clé.
// Iris n'en contient aucune, donc personne ne peut la sortir de l'application.
//
// L'adresse du relais, elle, se trouve dans Iris : il ne laisse passer que les demandes
// d'Iris (un seul modèle, taille limitée), et ne garde ni texte ni réponse.

const GROQ_URL = "https://api.groq.com/openai/v1/chat/completions";
const PATH = "/openai/v1/chat/completions";
// À garder égal à `GROQ_TEXT_MODEL` (shared/ai_models.py).
const MODEL = "openai/gpt-oss-120b";
const MAX_BODY_CHARS = 200_000;
// Au-delà, Groq refuse de toute façon : c'est sa limite gratuite par minute.
const MAX_ANSWER_TOKENS = 8000;
const GROQ_TIMEOUT_MS = 60_000;
const RETRY_AFTER_S = "60";
// Tout le reste est retiré : Groq facture à part certains outils, comme la recherche sur le web.
const ALLOWED_FIELDS = [
  "messages",
  "reasoning_effort",
  "include_reasoning",
  "response_format",
];

export default {
  async fetch(request, env) {
    if (request.method !== "POST" || new URL(request.url).pathname !== PATH) {
      return refusal(404, "Not found.");
    }
    const visitor = request.headers.get("CF-Connecting-IP") ?? "unknown";
    const { success } = await env.LIMITER.limit({ key: visitor });
    if (!success) {
      return refusal(429, "Too many requests.", RETRY_AFTER_S);
    }
    const body = await irisRequest(request);
    return body ? askGroq(body, env.GROQ_API_KEY) : refusal(400, "Not a request from Iris.");
  },
};

/** Lit la demande et n'en garde que ce qu'Iris envoie. `null` si elle ne lui ressemble pas. */
async function irisRequest(request) {
  // Taille annoncée d'abord : inutile de lire un envoi énorme pour le refuser.
  if (Number(request.headers.get("Content-Length")) > MAX_BODY_CHARS) {
    return null;
  }
  const text = await request.text();
  if (text.length > MAX_BODY_CHARS) {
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
    sent?.model === MODEL &&
    Array.isArray(sent.messages) &&
    Number.isInteger(tokens) &&
    tokens > 0 &&
    tokens <= MAX_ANSWER_TOKENS;
  if (!isFromIris) {
    return null;
  }
  const kept = ALLOWED_FIELDS.filter((name) => name in sent).map((name) => [name, sent[name]]);
  return { model: MODEL, max_completion_tokens: tokens, ...Object.fromEntries(kept) };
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
  const headers = retryAfter ? { "Retry-After": retryAfter } : {};
  return Response.json({ error: { message } }, { status, headers });
}
