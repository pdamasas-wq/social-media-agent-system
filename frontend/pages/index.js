import Head from 'next/head';
import { useState } from 'react';
import InputForm from '../components/InputForm';
import LoadingSpinner from '../components/LoadingSpinner';
import ResultsDisplay from '../components/ResultsDisplay';
import { generateStrategy } from '../lib/api';
import { runPipeline } from '../lib/agents';
import { BROWSER_MODE } from '../lib/mode';

export default function Home() {
  const [results, setResults] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [step, setStep] = useState('');

  const handleSubmit = async (form) => {
    setLoading(true);
    setError('');
    setResults(null);
    try {
      setResults(BROWSER_MODE ? await runPipeline({ ...form, onStep: setStep }) : await generateStrategy(form));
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
        <title>Social Media Strategist</title>
        <meta name="viewport" content="width=device-width, initial-scale=1" />
      </Head>
      <main className="container">
        <h1>Multi-Agent Social Media Content Strategist</h1>
        <p className="muted sub">Turn one blog post into LinkedIn, Twitter/X and Instagram content, with a review of each post.</p>
        <InputForm onSubmit={handleSubmit} disabled={loading} />
        {loading && <LoadingSpinner message={step} />}
        {error && <p className="error">{error}</p>}
        <ResultsDisplay results={results} />
      </main>
    </>
  );
}
