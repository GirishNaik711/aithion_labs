import { useState } from 'react';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router-dom';
import { getBrands, createBrand, deleteBrand } from '../lib/api';

export default function BrandsPage() {
  const queryClient = useQueryClient();
  const [name, setName] = useState('');
  const [desc, setDesc] = useState('');

  const { data: brands = [], isLoading } = useQuery({
    queryKey: ['brands'],
    queryFn: getBrands,
  });

  const createMut = useMutation({
    mutationFn: () => createBrand({ name, description: desc }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['brands'] });
      setName('');
      setDesc('');
    },
  });

  const deleteMut = useMutation({
    mutationFn: deleteBrand,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['brands'] }),
    onError: (err) => alert(`Delete failed: ${err.message || 'Unknown error'}`),
  });

  if (isLoading) return <p>Loading...</p>;

  return (
    <div>
      <h1 className="text-2xl font-bold mb-6">Brands</h1>

      <div className="bg-gray-900 rounded-lg p-4 mb-6 flex gap-3">
        <input
          className="bg-gray-800 rounded px-3 py-2 flex-1 text-sm"
          placeholder="Brand name"
          value={name}
          onChange={e => setName(e.target.value)}
        />
        <input
          className="bg-gray-800 rounded px-3 py-2 flex-1 text-sm"
          placeholder="Description (optional)"
          value={desc}
          onChange={e => setDesc(e.target.value)}
        />
        <button
          onClick={() => createMut.mutate()}
          disabled={!name}
          className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium"
        >
          Create
        </button>
      </div>

      <div className="grid gap-3">
        {brands.map(b => (
          <div key={b.id} className="bg-gray-900 rounded-lg p-4 flex items-center justify-between">
            <Link to={`/brands/${b.id}`} className="hover:text-indigo-400 transition">
              <h3 className="font-semibold">{b.name}</h3>
              {b.description && <p className="text-sm text-gray-400">{b.description}</p>}
            </Link>
            <button
              onClick={() => { if (window.confirm(`Delete brand "${b.name}"? This cannot be undone.`)) deleteMut.mutate(b.id); }}
              disabled={deleteMut.isPending}
              className="text-red-400 hover:text-red-300 text-sm disabled:opacity-50"
            >
              {deleteMut.isPending ? 'Deleting...' : 'Delete'}
            </button>
          </div>
        ))}
        {brands.length === 0 && (
          <p className="text-gray-500 text-sm">No brands yet. Create one above.</p>
        )}
      </div>
    </div>
  );
}