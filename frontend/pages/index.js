import Head from 'next/head';
import { useRef, useState } from 'react';
import CampaignForm from '../components/CampaignForm';
import CampaignResults from '../components/CampaignResults';
import CompetitorForm from '../components/CompetitorForm';
import CompetitorResults from '../components/CompetitorResults';
import InputForm from '../components/InputForm';
import KeyBox, { useApiKey } from '../components/KeyBox';
import LoadingSpinner from '../components/LoadingSpinner';
import ResultsDisplay from '../components/ResultsDisplay';
import ReviewForm from '../components/ReviewForm';
import ReviewResults from '../components/ReviewResults';
import { analyzeCompetitors, createCampaign, generateStrategy, reviewCampaign } from '../lib/api';
import { runPipeline } from '../lib/agents';
import { runCampaign, runCompetitors, runReview } from '../lib/campaign';
import { BROWSER_MODE } from '../lib/mode';

const VIEWS = {
  competitors: {
    label: '1. Competitors',
    sub: 'The Competitor Analyst finds what works for your competitors on social media and turns it into practices adapted to your brand.',
    Form: CompetitorForm, Results: CompetitorResults, browser: runCompetitors, server: analyzeCompetitors,
    wait: 'The Competitor Analyst is studying your competitors…',
  },
  campaign: {
    label: '2. Organic campaign',
    sub: 'A strategist, one specialist per network and a community manager plan a multi-week organic campaign that sends traffic to your website.',
    Form: CampaignForm, Results: CampaignResults, browser: runCampaign, server: createCampaign,
    wait: 'The strategist plans first, then the network agents and community manager work in parallel. This can take a minute or two.',
  },
  monitor: {
    label: '3. Performance monitor',
    sub: 'Paste last week’s numbers from every network. KPIs are calculated, and the Growth Monitor agent says what to change next week.',
    Form: ReviewForm, Results: ReviewResults, browser: runReview, server: reviewCampaign,
    wait: 'The Growth Monitor is reading your numbers…',
  },
  article: {
    label: 'Post from article',
    sub: 'Turn one blog post into LinkedIn, Twitter/X and Instagram content, with a review of each post.',
    Form: InputForm, Results: ResultsDisplay, browser: runPipeline, server: generateStrategy,
    wait: '',
  },
};

export default function Home() {
  const [view, setView] = useState('competitors');
  const [results, setResults] = useState({});
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [step, setStep] = useState('');
  const [prefill, setPrefill] = useState(null);
  const key = useApiKey();
  const formInputs = useRef({});
  const v = VIEWS[view];

  const useInCampaign = (res) => {
    const f = formInputs.current.competitors || {};
    setPrefill({
      competitorInsights: res.analysis, business: f.business, offer: f.offer,
      targetAudience: f.targetAudience, language: f.language, platforms: f.platforms,
    });
    setView('campaign');
    window.scrollTo({ top: 0, behavior: 'smooth' });
  };

  const handleSubmit = async (form) => {
    formInputs.current[view] = form;
    setLoading(true);
    setError('');
    setResults((r) => ({ ...r, [view]: null }));
    try {
      let out;
      if (BROWSER_MODE) {
        const { provider, token } = key.save();
        if (!token) throw new Error('Enter your API key first.');
        out = await v.browser({ ...form, provider, token, onStep: setStep });
      } else {
        out = await v.server(form);
      }
      setResults((r) => ({ ...r, [view]: out }));
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
      setStep('');
    }
  };

  return (
    <>
      <Head>
        <title>Social Media Agents</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </Head>
      <main className="container">
        <h1>Social Media Growth Agents</h1>
        <div className="tabs nav" role="tablist">
          {Object.entries(VIEWS).map(([id, x]) => (
            <button key={id} type="button" role="tab" aria-selected={view === id} className={view === id ? 'tab active' : 'tab'}
              disabled={loading} onClick={() => { setView(id); setError(''); }}>{x.label}</button>
          ))}
        </div>
        <p className="muted sub">{v.sub}</p>
        {BROWSER_MODE && <KeyBox k={key} />}
        {Object.entries(VIEWS).map(([id, x]) => (
          <div key={id} hidden={id !== view}>
            <x.Form onSubmit={handleSubmit} disabled={loading} prefill={id === 'campaign' ? prefill : undefined} />
          </div>
        ))}
        {loading && <LoadingSpinner message={step || v.wait} />}
        {error && <p className="error">{error}</p>}
        <v.Results results={results[view]} onUse={view === 'competitors' ? useInCampaign : undefined} />
      </main>
    </>
  );
}
