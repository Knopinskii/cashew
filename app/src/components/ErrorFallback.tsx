import { Button } from "./ui";

// Shown instead of a blank page when a component throws while rendering.
// A plain <a> and a full reload on purpose: after a crash the router and the
// component tree may be in a broken state, so start from scratch.
export default function ErrorFallback() {
  return (
    <div className="min-h-screen bg-stone-50 flex items-center justify-center px-6">
      <div className="bg-white rounded-3xl shadow-sm p-8 w-full max-w-sm text-center">
        <h1 className="text-2xl font-semibold text-stone-900 mb-1">
          Something went wrong
        </h1>
        <p className="text-sm text-stone-400 mb-6">
          The page hit an unexpected error. Reloading usually fixes it.
        </p>
        <Button onClick={() => window.location.assign("/")}>Reload</Button>
      </div>
    </div>
  );
}
