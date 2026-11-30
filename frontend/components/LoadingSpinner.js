export default function LoadingSpinner() {
  return (
    <div className="loading" role="status">
      <span className="spinner" aria-hidden="true" />
      <span>The agents are working: editor brief, then three platform writers, then analytics. This can take a minute.</span>
    </div>
  );
}
