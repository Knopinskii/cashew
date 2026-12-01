import { Link } from "react-router-dom";
import { Button } from "../components/ui";

export default function NotFound() {
  return (
    <div className="min-h-screen bg-stone-50 flex items-center justify-center px-6">
      <div className="bg-white rounded-3xl shadow-sm p-8 w-full max-w-sm text-center">
        <p className="text-xs font-semibold text-amber-600 tracking-widest mb-2">
          404
        </p>
        <h1 className="text-2xl font-semibold text-stone-900 mb-1">
          Page not found
        </h1>
        <p className="text-sm text-stone-400 mb-6">
          There is nothing at this address.
        </p>
        <Link to="/">
          <Button>Go to the start</Button>
        </Link>
      </div>
    </div>
  );
}
