import Link from "next/link";

export default function NotFound(): React.JSX.Element {
  return (
    <div className="min-h-screen bg-gray-50 p-8 flex items-center justify-center">
      <div className="bg-white p-6 rounded-2xl border border-gray-200 max-w-md space-y-3 text-center">
        <h1 className="text-lg font-semibold text-gray-900">Page not found</h1>
        <p className="text-xs text-gray-600">The page you requested does not exist.</p>
        <Link
          href="/"
          className="inline-block bg-blue-600 hover:bg-blue-700 text-white text-xs font-medium px-3 py-2 rounded-lg"
        >
          Back to Prompt Enhancer
        </Link>
      </div>
    </div>
  );
}
