import { useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { getBrand, getProjects, createProject, getPreferences, updatePreferences } from '../lib/api';

export default function BrandDetailPage() {
  const { brandId } = useParams();
  const queryClient = useQueryClient();
  const [projName, setProjName] = useState('');
  const [showPrefs, setShowPrefs] = useState(false);
  // prefsSaveState drives the feedback banner in PreferencesForm
  const [prefsSaveState, setPrefsSaveState] = useState(null); // null | 'saved' | 'error'
  const [prefsSaveError, setPrefsSaveError] = useState('');

  const { data: brand } = useQuery({ queryKey: ['brand', brandId], queryFn: () => getBrand(brandId) });
  const { data: projects = [] } = useQuery({ queryKey: ['projects', brandId], queryFn: () => getProjects(brandId) });
  const { data: prefs } = useQuery({ queryKey: ['prefs', brandId], queryFn: () => getPreferences(brandId) });

  const createMut = useMutation({
    mutationFn: () => createProject(brandId, { name: projName }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['projects', brandId] });
      setProjName('');
    },
  });

  const prefsMut = useMutation({
    mutationFn: (data) => updatePreferences(brandId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['prefs', brandId] });
      // Show "Preferences saved!" banner and auto-dismiss after 3s
      setPrefsSaveState('saved');
      setTimeout(() => setPrefsSaveState(null), 3000);
    },
    onError: (err) => {
      setPrefsSaveError(err?.response?.data?.detail || 'Failed to save preferences.');
      setPrefsSaveState('error');
    },
  });

  return (
    <div>
      <Link to="/" className="text-sm text-indigo-400 hover:underline">← Back to Brands</Link>
      <h1 className="text-2xl font-bold mt-2 mb-6">{brand?.name || 'Loading...'}</h1>

      {/* Create Project */}
      <div className="bg-gray-900 rounded-lg p-4 mb-6 flex gap-3">
        <input
          className="bg-gray-800 rounded px-3 py-2 flex-1 text-sm"
          placeholder="New project name"
          value={projName}
          onChange={e => setProjName(e.target.value)}
        />
        <button
          onClick={() => createMut.mutate()}
          disabled={!projName}
          className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium"
        >
          Create Project
        </button>
      </div>

      {/* Projects List */}
      <div className="grid gap-3 mb-8">
        {projects.map(p => (
          <Link
            key={p.id}
            to={`/projects/${p.id}`}
            className="bg-gray-900 rounded-lg p-4 hover:bg-gray-800 transition"
          >
            <h3 className="font-semibold">{p.name}</h3>
            <p className="text-sm text-gray-400">Status: {p.status}</p>
          </Link>
        ))}
        {projects.length === 0 && (
          <p className="text-gray-500 text-sm">No projects yet.</p>
        )}
      </div>

      {/* Preferences */}
      <button
        onClick={() => setShowPrefs(!showPrefs)}
        className="text-sm text-indigo-400 hover:underline mb-4"
      >
        {showPrefs ? 'Hide' : 'Show'} Brand Preferences
      </button>

      {showPrefs && prefs && (
        <PreferencesForm
          prefs={prefs}
          onSave={(data) => {
            setPrefsSaveState(null);
            prefsMut.mutate(data);
          }}
          isSaving={prefsMut.isPending}
          saveState={prefsSaveState}
          saveError={prefsSaveError}
        />
      )}
    </div>
  );
}

function PreferencesForm({ prefs, onSave, isSaving, saveState, saveError }) {
  const [form, setForm] = useState({
    tone: prefs.tone || 'professional',
    target_audience: prefs.target_audience || 'general',
    caption_font: prefs.caption_font || 'Arial',
    caption_color: prefs.caption_color || '#FFFFFF',
    caption_size: prefs.caption_size || 48,
    caption_position: prefs.caption_position || 'bottom',
    default_clip_duration_min: prefs.default_clip_duration_min || 15,
    default_clip_duration_max: prefs.default_clip_duration_max || 60,
  });

  const options = {
    tone: ['professional', 'casual', 'energetic', 'witty', 'educational'],
    target_audience: ['general', 'business', 'youth', 'tech', 'creatives'],
    caption_font: ['Arial', 'Helvetica', 'Roboto', 'Montserrat', 'Open Sans'],
    caption_color: [
      { label: 'White', value: '#FFFFFF' },
      { label: 'Yellow', value: '#FFFF00' },
      { label: 'Cyan', value: '#00FFFF' },
      { label: 'Green', value: '#00FF00' },
      { label: 'Magenta', value: '#FF00FF' },
    ],
    caption_position: ['bottom', 'top', 'center'],
  };

  const update = (key, val) => setForm(prev => ({ ...prev, [key]: val }));

  const renderField = (key, val) => {
    const label = key.replace(/_/g, ' ');
    
    if (options[key]) {
      return (
        <div key={key}>
          <label className="text-xs text-gray-400 block mb-1 capitalize">{label}</label>
          <select
            className="bg-gray-800 rounded px-3 py-2 w-full text-sm border-r-8 border-transparent"
            value={val}
            onChange={e => update(key, e.target.value)}
          >
            {options[key].map(opt => {
              const optLabel = typeof opt === 'string' ? opt : opt.label;
              const optValue = typeof opt === 'string' ? opt : opt.value;
              return (
                <option key={optValue} value={optValue}>
                  {optLabel}
                </option>
              );
            })}
          </select>
        </div>
      );
    }

    return (
      <div key={key}>
        <label className="text-xs text-gray-400 block mb-1 capitalize">{label}</label>
        <input
          type={typeof val === 'number' ? 'number' : 'text'}
          className="bg-gray-800 rounded px-3 py-2 w-full text-sm"
          value={val}
          onChange={e => update(key, typeof val === 'number' ? parseInt(e.target.value) || 0 : e.target.value)}
        />
      </div>
    );
  };

  return (
    <div className="bg-gray-900 rounded-lg p-4 grid grid-cols-1 md:grid-cols-2 gap-4">
      {Object.entries(form).map(([key, val]) => renderField(key, val))}
      <div className="md:col-span-2 flex items-center gap-4 mt-2">
        <button
          onClick={() => onSave(form)}
          disabled={isSaving}
          className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-6 py-2 rounded text-sm font-medium transition"
        >
          {isSaving ? 'Saving...' : 'Save Preferences'}
        </button>

        {saveState === 'saved' && (
          <span className="text-sm text-green-400 font-medium">
            ✓ Preferences saved!
          </span>
        )}

        {saveState === 'error' && (
          <span className="text-sm text-red-400">
            {saveError}
          </span>
        )}
      </div>
    </div>
  );
}