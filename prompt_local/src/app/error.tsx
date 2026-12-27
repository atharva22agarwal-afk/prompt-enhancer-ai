"use client";

interface ErrorProps {
  error: Error & { digest?: string };
  reset: () => void;
}

export default function Error({ error, reset }: ErrorProps): React.JSX.Element {
  return (
    <div className="min-h-screen bg-gray-50 p-8 flex items-center justify-center">
      <div className="bg-white p-6 rounded-2xl border border-gray-200 max-w-md space-y-3">
        <h1 className="text-lg font-semibold text-gray-900">Something went wrong</h1>
        <p className="text-xs text-gray-600 break-words">{error.message}</p>
        <button
          type="button"
          onClick={reset}
          className="bg-blue-600 hover:bg-blue-700 text-white text-xs font-medium px-3 py-2 rounded-lg cursor-pointer"
        >
          Try again
        </button>
      </div>
    </div>
  );
}
