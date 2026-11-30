// Browser version of the agent pipeline (used by the free static Hugging Face Space).
// Mirrors backend/agents/*.py: calls Hugging Face Inference Providers directly with the
// user's own token, which never leaves their browser except to go to Hugging Face.

// Two providers, both callable straight from the browser with the user's own key:
//  - gemini: Google AI Studio free tier (default)
//  - hf:     Hugging Face Inference Providers (needs HF credits)
export const PROVIDERS = {
  gemini: {
    label: 'Google Gemini (free)',
    keyLabel: 'Google Gemini API key',
    placeholder: 'AIza...',
    keyUrl: 'https://aistudio.google.com/apikey',
    keyHelp: 'Get a free key at aistudio.google.com/apikey.',
  },
  hf: {
    label: 'Hugging Face',
    keyLabel: 'Hugging Face token',
    placeholder: 'hf_...',
    keyUrl: 'https://huggingface.co/settings/tokens/new?tokenType=fineGrained',
    keyHelp: 'Needs the "Make calls to Inference Providers" permission and HF credits.',
  },
};

const HF_URL = 'https://router.huggingface.co/v1/chat/completions';
export const HF_MODEL = process.env.NEXT_PUBLIC_HF_MODEL || 'openai/gpt-oss-120b';
// Tried in order; a model that no longer exists (404) falls through to the next.
const GEMINI_MODELS = ['gemini-flash-latest', 'gemini-2.5-flash', 'gemini-2.0-flash'];
const GEMINI_URL = (m) => `https://generativelanguage.googleapis.com/v1beta/models/${m}:generateContent`;
const MAX_CONTENT_CHARS = 6000;

class FatalError extends Error {}
class ModelGone extends Error {}

async function callGemini({ key, model, system, user, temperature }) {
  const res = await fetch(GEMINI_URL(model), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'x-goog-api-key': key },
    body: JSON.stringify({
      systemInstruction: { parts: [{ text: system }] },
      contents: [{ role: 'user', parts: [{ text: user }] }],
      generationConfig: { temperature, maxOutputTokens: 4096 },
    }),
  });
  const data = await res.json().catch(() => ({}));
  const msg = data.error?.message || `Gemini request failed (${res.status})`;
  if (res.status === 404) throw new ModelGone(msg);
  if (res.status === 400 && /api key/i.test(msg)) throw new FatalError('Google rejected the API key. Check that you copied the whole key.');
  if (res.status === 401 || res.status === 403) throw new FatalError(`Google rejected the API key: ${msg}`);
  if (!res.ok) throw Object.assign(new Error(msg), { status: res.status });
  const text = (data.candidates?.[0]?.content?.parts || []).filter((p) => !p.thought).map((p) => p.text || '').join('').trim();
  if (!text) throw new Error('The model returned an empty answer.');
  return text;
}

async function callHF({ key, system, user, temperature, maxTokens }) {
  const res = await fetch(HF_URL, {
    method: 'POST',
    headers: { Authorization: `Bearer ${key}`, 'Content-Type': 'application/json' },
    body: JSON.stringify({
      model: HF_MODEL,
      // "Reasoning: low" keeps reasoning models (like gpt-oss) fast; others ignore it.
      messages: [{ role: 'system', content: `${system}\nReasoning: low` }, { role: 'user', content: user }],
      temperature,
      max_tokens: maxTokens,
    }),
  });
  const data = await res.json().catch(() => ({}));
  const msg = data.error?.message || data.error || `Model request failed (${res.status})`;
  if (res.status === 401 || res.status === 403) throw new FatalError(`Hugging Face rejected the token: ${msg}`);
  if (res.status === 402) throw new FatalError('Hugging Face says you have no inference credits left. Use Google Gemini instead.');
  if (!res.ok) throw Object.assign(new Error(msg), { status: res.status });
  const text = data.choices?.[0]?.message?.content?.trim();
  if (!text) throw new Error('The model returned an empty answer.');
  return text;
}

export function makeCaller(provider, key) {
  let geminiIdx = 0;
  return async function chat(opts) {
    let lastErr;
    for (let attempt = 0; attempt < 4; attempt++) {
      try {
        if (provider === 'hf') return await callHF({ key, ...opts });
        return await callGemini({ key, model: GEMINI_MODELS[geminiIdx], ...opts });
      } catch (err) {
        lastErr = err;
        if (err instanceof FatalError) throw err;
        if (err instanceof ModelGone) {
          if (provider === 'gemini' && geminiIdx < GEMINI_MODELS.length - 1) { geminiIdx++; attempt--; continue; }
          throw err;
        }
        // 429 = free-tier rate limit: wait longer before retrying.
        const wait = err.status === 429 ? 15000 * (attempt + 1) : 2000 * (attempt + 1);
        await new Promise((r) => setTimeout(r, wait));
      }
    }
    if (lastErr?.status === 429) throw new Error('Free-tier rate limit reached. Wait a minute and try again.');
    throw lastErr;
  };
}

const PLATFORMS = {
  linkedin: {
    name: 'LinkedIn',
    guidelines: 'Professional and insightful. Strong first line hook, short paragraphs, under 200 words, end with a question to drive comments, 3 relevant hashtags max.',
  },
  twitter: {
    name: 'Twitter/X',
    guidelines: 'Write a thread of 3-5 tweets, each under 280 characters, numbered like 1/, 2/. Punchy first tweet. 1-2 hashtags total.',
  },
  instagram: {
    name: 'Instagram',
    guidelines: "Write a caption with an attention-grabbing first line, short lines, a few emojis, a call to action, and 8-12 hashtags at the end. Then add a line 'Visual idea:' describing the image or carousel to pair with it.",
  },
};

export async function runPipeline({ provider = 'gemini', token, content, brandVoice, targetAudience, keyMessage, onStep = () => {} }) {
  const text = content.trim().slice(0, MAX_CONTENT_CHARS);
  const call = makeCaller(provider, token);

  onStep('Chief Editor is writing the brief…');
  const analysis = await call({
    system: 'You are the chief editor of a social media team. You read source content and write a concise strategic brief that platform specialists will follow.',
    temperature: 0.5,
    maxTokens: 1200,
    user: `Analyze this blog content and write a strategic brief.

Brand voice: ${brandVoice}
Target audience: ${targetAudience}
Key message to emphasize: ${keyMessage}

Content:
"""
${text}
"""

Provide, using short bullet points:
1. Key themes and messages
2. Emotional tone
3. Viral potential (1-10) with a one-line reason
4. Which platforms (LinkedIn, Twitter/X, Instagram) suit this best, and why
5. Specific angle each platform specialist should take`,
  });

  onStep('LinkedIn, Twitter/X and Instagram agents are writing…');
  const keys = Object.keys(PLATFORMS);
  const posts = await Promise.all(keys.map((k) => call({
    system: `You are an expert ${PLATFORMS[k].name} copywriter. Output only the post, no preamble.`,
    temperature: 0.8,
    maxTokens: 1200,
    user: `Write a ${PLATFORMS[k].name} post.

Platform guidelines: ${PLATFORMS[k].guidelines}
Brand voice: ${brandVoice}
Key message: ${keyMessage}

Chief editor's brief:
${analysis}

Source content (excerpt):
"""
${text.slice(0, 3000)}
"""`,
  })));
  const contentOut = Object.fromEntries(keys.map((k, i) => [k, posts[i]]));

  onStep('Analytics agent is reviewing each post…');
  const reviews = await Promise.all(keys.map((k) => call({
    system: 'You are a social media analyst. You give short, actionable, honest assessments.',
    temperature: 0.3,
    maxTokens: 800,
    user: `Evaluate this ${PLATFORMS[k].name} post.

Intended brand voice: ${brandVoice}

Post:
"""
${contentOut[k]}
"""

Reply in exactly this format:
Engagement score: X/10
Brand voice alignment: X/10
Best time to post: ...
Improvements:
- ...
- ...`,
  })));

  return {
    analysis,
    content: contentOut,
    analytics: Object.fromEntries(keys.map((k, i) => [k, reviews[i]])),
    meta: { model: provider === 'hf' ? HF_MODEL : 'Google Gemini', mock: false, source_chars: text.length },
  };
}
