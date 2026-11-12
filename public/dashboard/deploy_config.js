const localHosts = new Set(['localhost', '127.0.0.1', '::1']);

export const reviewDeployment = typeof window !== 'undefined'
  && (!localHosts.has(window.location.hostname)
    || new URLSearchParams(window.location.search).get('review') === '1');

// Choose the views published on non-local hosts here.
export const reviewModules = new Set(['overview', 'stocks', 'metrics', 'candidate_history']);
export const reviewSymbols = ['ADVANC', 'KBANK', 'BBL', 'KTB', 'SCB', 'TRUE', 'TTB'];
