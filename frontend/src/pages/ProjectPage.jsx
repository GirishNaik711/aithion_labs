import { useRef, useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { getProject, getVideos, uploadVideo, getProjectRecordingSessions, createRecordingSession } from '../lib/api';

export default function ProjectPage() {
  const { projectId } = useParams();
  const queryClient = useQueryClient();
  const fileRef = useRef();
  const [showSessionForm, setShowSessionForm] = useState(false);
  const [sessionName, setSessionName] = useState('');
  const [sessionType, setSessionType] = useState('single');
  const [speakerCount, setSpeakerCount] = useState('2');
  const [isMultiSpeaker, setIsMultiSpeaker] = useState(false);

  const { data: project } = useQuery({ queryKey: ['project', projectId], queryFn: () => getProject(projectId) });
  const { data: videos = [] } = useQuery({ queryKey: ['videos', projectId], queryFn: () => getVideos(projectId) });
  const { data: sessions = [] } = useQuery({ queryKey: ['sessions', projectId], queryFn: () => getProjectRecordingSessions(projectId) });

  const createSessionMut = useMutation({
    mutationFn: () => createRecordingSession({ project_id: projectId, name: sessionName, session_type: sessionType, speaker_count: parseInt(speakerCount) }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['sessions', projectId] });
      setShowSessionForm(false);
      setSessionName('');
      setSessionType('single');
      setSpeakerCount('2');
    },
    onError: (err) => alert(`Failed to create session: ${err.message || 'Unknown error'}`),
  });

  const uploadMut = useMutation({
    mutationFn: (file) => uploadVideo(projectId, file, isMultiSpeaker),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['videos', projectId] });
      if (fileRef.current) fileRef.current.value = '';
      setIsMultiSpeaker(false);
    },
  });

  const handleUpload = () => {
    const file = fileRef.current?.files?.[0];
    if (file) uploadMut.mutate(file);
  };

  const statusColor = (status) => {
    const map = {
      uploaded: 'text-yellow-400', ingested: 'text-blue-400', transcribed: 'text-purple-400',
      processing: 'text-orange-400', completed: 'text-green-400', failed: 'text-red-400',
    };
    return map[status] || 'text-gray-400';
  };

  return (
    <div>
      <Link to={project ? `/brands/${project.brand_id}` : '/'} className="text-sm text-indigo-400 hover:underline">
        ← Back
      </Link>
      <h1 className="text-2xl font-bold mt-2 mb-6">{project?.name || 'Loading...'}</h1>

      {/* Upload */}
      <div className="bg-gray-900 rounded-lg p-4 mb-6">
        <div className="flex gap-3 items-center">
          <input ref={fileRef} type="file" accept="video/*" className="text-sm flex-1" />
          <label className="flex items-center gap-2 text-sm text-gray-300 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={isMultiSpeaker}
              onChange={(e) => setIsMultiSpeaker(e.target.checked)}
              className="rounded bg-gray-800 border-gray-600"
            />
            Multi-speaker (Zoom, 3+ people)
          </label>
          <button
            onClick={handleUpload}
            disabled={uploadMut.isPending}
            className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium"
          >
            {uploadMut.isPending ? 'Uploading...' : 'Upload Video'}
          </button>
        </div>
      </div>

      {/* Videos */}
      <div className="grid gap-3">
        {videos.map(v => (
          <Link
            key={v.id}
            to={`/videos/${v.id}`}
            className="bg-gray-900 rounded-lg p-4 hover:bg-gray-800 transition"
          >
            <div className="flex justify-between items-center">
              <div>
                <h3 className="font-semibold">{v.filename}</h3>
                <p className="text-sm text-gray-400">
                  {v.duration ? `${Math.round(v.duration)}s` : ''} {v.width && v.height ? `• ${v.width}×${v.height}` : ''}
                </p>
              </div>
              <span className={`text-sm font-medium ${statusColor(v.status)}`}>{v.status}</span>
            </div>
          </Link>
        ))}
        {videos.length === 0 && (
          <p className="text-gray-500 text-sm">No videos yet. Upload one above.</p>
        )}
      </div>

      {/* Recording Sessions */}
      <div className="mt-8">
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-lg font-semibold">Recording Sessions</h2>
          <button
            onClick={() => setShowSessionForm(!showSessionForm)}
            className="bg-indigo-600 hover:bg-indigo-500 px-4 py-2 rounded text-sm font-medium"
          >
            {showSessionForm ? 'Cancel' : 'New Recording Session'}
          </button>
        </div>

        {showSessionForm && (
          <div className="bg-gray-900 rounded-lg p-4 mb-4">
            <div className="flex gap-3 items-end flex-wrap">
              <div>
                <label className="block text-xs text-gray-400 mb-1">Name</label>
                <input
                  type="text"
                  value={sessionName}
                  onChange={(e) => setSessionName(e.target.value)}
                  placeholder="Session name"
                  className="bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm w-48"
                />
              </div>
              <div>
                <label className="block text-xs text-gray-400 mb-1">Type</label>
                <select
                  value={sessionType}
                  onChange={(e) => setSessionType(e.target.value)}
                  className="bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
                >
                  <option value="single">Single Camera</option>
                  <option value="multi_cam">Multi-Camera</option>
                  <option value="zoom_gallery">Zoom Gallery</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-gray-400 mb-1">Speakers</label>
                <input
                  type="number"
                  value={speakerCount}
                  onChange={(e) => setSpeakerCount(e.target.value)}
                  min="1"
                  max="10"
                  className="bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm w-20"
                />
              </div>
              <button
                onClick={() => createSessionMut.mutate()}
                disabled={createSessionMut.isPending || !sessionName.trim()}
                className="bg-green-600 hover:bg-green-500 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium"
              >
                {createSessionMut.isPending ? 'Creating...' : 'Create'}
              </button>
            </div>
            {createSessionMut.isError && (
              <p className="text-red-400 text-sm mt-2">Failed to create session.</p>
            )}
          </div>
        )}

        <div className="grid gap-3">
          {sessions.map(s => (
            <Link
              key={s.id}
              to={`/sessions/${s.id}`}
              className="bg-gray-900 rounded-lg p-4 hover:bg-gray-800 transition"
            >
              <div className="flex justify-between items-center">
                <div className="flex items-center gap-3">
                  <h3 className="font-semibold">{s.name}</h3>
                  <span className="text-xs font-medium px-2 py-0.5 rounded bg-indigo-600 text-indigo-100">
                    {s.session_type === 'multi_cam' ? 'Multi-Camera' : s.session_type === 'zoom_gallery' ? 'Zoom Gallery' : 'Single'}
                  </span>
                  <span className="text-xs text-gray-400">{s.speaker_count} speaker{s.speaker_count !== 1 ? 's' : ''}</span>
                </div>
                <span className={`text-xs font-medium px-2 py-0.5 rounded ${s.status === 'complete' ? 'bg-green-600 text-green-100' :
                    s.status === 'processing' ? 'bg-yellow-600 text-yellow-100' :
                      s.status === 'failed' ? 'bg-red-600 text-red-100' :
                        'bg-gray-600 text-gray-100'
                  }`}>
                  {s.status}
                </span>
              </div>
            </Link>
          ))}
          {sessions.length === 0 && (
            <p className="text-gray-500 text-sm">No recording sessions yet.</p>
          )}
        </div>
      </div>
    </div>
  );
}