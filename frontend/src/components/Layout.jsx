import { Link, Outlet } from 'react-router-dom';

export default function Layout() {
  return (
    <div className="min-h-screen bg-gray-950 text-gray-100">
      <nav className="bg-gray-900 border-b border-gray-800 px-6 py-3 flex items-center justify-between">
        <Link to="/" className="text-xl font-bold text-indigo-400">
          Aithon
        </Link>
        <div className="flex gap-4 text-sm">
          <Link to="/" className="hover:text-indigo-400 transition">Brands</Link>
          <Link to="/credits" className="hover:text-indigo-400 transition">Credits</Link>
        </div>
      </nav>
      <main className="max-w-6xl mx-auto px-6 py-8">
        <Outlet />
      </main>
    </div>
  );
}