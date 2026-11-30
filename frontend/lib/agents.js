// Browser version of the agent pipeline (used by the free static Hugging Face Space).
// Mirrors backend/agents/*.py: calls Hugging Face Inference Providers directly with the
// user's own token, which never leaves their browser except to go to Hugging Face.

const ROUTER_URL = 'https://router.huggingface.co/v1/chat/completions';
export const DEFAULT_MODEL = process.env.NEXT_PUBLIC_HF_MODEL || 'openai/gpt-oss-120b';
const MAX_CONTENT_CHARS = 6000;

async function chat({ token, model, system, user, temperature, maxTokens }) {
  let lastErr;
  for (let attempt = 0; attempt < 3; attempt++) {
    try {
      const res = await fetch(ROUTER_URL, {
        method: 'POST',
        headers: { Authorization: `Bearer ${token}`, 'Content-Type': 'application/json' },
        body: JSON.stringify({
          model,
          messages: [
            // "Reasoning: low" keeps reasoning models (like gpt-oss) fast; others ignore it.
            { role: 'system', content: `${system}\nReasoning: low` },
            { role: 'user', content: user },
          ],
          temperature,
          max_tokens: maxTokens,
        }),
      });
      const data = await res.json().catch(() => ({}));
      if (res.status === 401 || res.status === 403) {
        throw Object.assign(new Error('Hugging Face rejected the token. Check that it is correct and allows "Inference Providers".'), { fatal: true });
      }
      if (res.status === 402) {
        throw Object.assign(new Error('Your monthly free Hugging Face inference credit is used up.'), { fatal: true });
      }
      if (!res.ok) throw new Error(data.error?.message || data.error || `Model request failed (${res.status})`);
      const text = data.choices?.[0]?.message?.content?.trim();
      if (!text) throw new Error('The model returned an empty answer.');
      return text;
    } catch (err) {
      lastErr = err;
      if (err.fatal) throw err;
      await new Promise((r) => setTimeout(r, 2000 * (attempt + 1)));
    }
  }
  throw lastErr;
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

export async function runPipeline({ token, model = DEFAULT_MODEL, content, brandVoice, targetAudience, keyMessage, onStep = () => {} }) {
  const text = content.trim().slice(0, MAX_CONTENT_CHARS);
  const call = (opts) => chat({ token, model, ...opts });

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
    meta: { model, mock: false, source_chars: text.length },
  };
}
