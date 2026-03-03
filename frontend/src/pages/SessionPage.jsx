import { useParams, Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { useRef, useState } from 'react';
import {
  getRecordingSession, uploadSessionVideo, startSessionCoordinator, getSessionClips
} from '../lib/api';

const STATUS_COLORS = {
  pending: 'bg-gray-600 text-gray-100',
  processing: 'bg-yellow-600 text-yellow-100',
  complete: 'bg-green-600 text-green-100',
  failed: 'bg-red-600 text-red-100',
};

const TYPE_LABELS = {
  single: 'Single Camera',
  multi_cam: 'Multi-Camera',
  zoom_gallery: 'Zoom Gallery',
};

const CAMERA_ROLES = ['speaker_1', 'speaker_2', 'speaker_3', 'speaker_4', 'wide', 'combined'];

function stageLabel(workflow) {
  if (!workflow) return 'No workflow';
  return workflow.current_stage?.replace(/_/g, ' ') || workflow.status || 'Unknown';
}

export default function SessionPage() {
  const { sessionId } = useParams();
  const queryClient = useQueryClient();
  const fileRef = useRef();
  const [cameraRole, setCameraRole] = useState('speaker_1');
  const [speakerLabel, setSpeakerLabel] = useState('');

  const { data: session, isLoading } = useQuery({
    queryKey: ['session', sessionId],
    queryFn: () => getRecordingSession(sessionId),
    refetchInterval: (query) => query.state.data?.status === 'processing' ? 3000 : false,
  });

  const { data: clips } = useQuery({
    queryKey: ['session-clips', sessionId],
    queryFn: () => getSessionClips(sessionId),
    enabled: session?.status === 'complete',
    refetchInterval: (query) => (!query.state.data || Object.keys(query.state.data).length === 0) ? 5000 : false,
  });

  const uploadMutation = useMutation({
    mutationFn: () => uploadSessionVideo(sessionId, fileRef.current.files[0], cameraRole, speakerLabel || undefined),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['session', sessionId] });
      if (fileRef.current) fileRef.current.value = '';
      setSpeakerLabel('');
    },
  });

  const startMutation = useMutation({
    mutationFn: () => startSessionCoordinator(sessionId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['session', sessionId] }),
  });

  const handleUpload = () => {
    const file = fileRef.current?.files?.[0];
    if (file) uploadMutation.mutate();
  };

  const handleExport = () => {
    window.open(`/api/recording-sessions/${sessionId}/export`, '_blank');
  };

  // Check if all source videos are ready for processing
  const allVideosReady = session?.source_videos?.length > 0 && session.source_videos.every(v => {
    const stage = v.workflow?.current_stage;
    return stage === 'review_output' || stage === 'complete';
  });
  const canStart = allVideosReady && session?.status === 'pending';

  // clips is already grouped by speaker key from the API: {"speaker_1": [...], "speaker_2": [...]}
  const clipsBySpeaker = (clips && typeof clips === 'object' && !Array.isArray(clips)) ? clips : {};

  if (isLoading) {
    return <p className="text-gray-400">Loading session...</p>;
  }

  if (!session) {
    return <p className="text-gray-400">Session not found.</p>;
  }

  return (
    <div>
      <Link to={session.project_id ? `/projects/${session.project_id}` : '/'} className="text-sm text-indigo-400 hover:underline">
        &larr; Back to Project
      </Link>

      {/* Header */}
      <div className="flex items-center gap-3 mt-2 mb-6 flex-wrap">
        <h1 className="text-2xl font-bold">{session.name}</h1>
        <span className="text-xs font-medium px-2 py-0.5 rounded bg-indigo-600 text-indigo-100">
          {TYPE_LABELS[session.session_type] || session.session_type}
        </span>
        <span className="text-xs font-medium px-2 py-0.5 rounded bg-gray-700 text-gray-200">
          {session.speaker_count} speaker{session.speaker_count !== 1 ? 's' : ''}
        </span>
        <span className={`text-xs font-medium px-2 py-0.5 rounded ${STATUS_COLORS[session.status] || 'bg-gray-600 text-gray-100'}`}>
          {session.status}
        </span>
      </div>

      {/* Source Videos */}
      <h2 className="text-lg font-semibold mb-3">Source Videos</h2>
      <div className="grid gap-3 mb-6">
        {session.source_videos?.map(v => (
          <Link
            key={v.id}
            to={`/videos/${v.id}`}
            className="bg-gray-900 rounded-lg p-4 hover:bg-gray-800 transition"
          >
            <div className="flex justify-between items-center">
              <div className="flex items-center gap-3">
                <span className="font-semibold">{v.filename}</span>
                <span className="text-xs font-medium px-2 py-0.5 rounded bg-gray-700 text-gray-300">
                  {v.camera_role || 'N/A'}
                </span>
              </div>
              <span className="text-sm text-gray-400">{stageLabel(v.workflow)}</span>
            </div>
          </Link>
        ))}
        {(!session.source_videos || session.source_videos.length === 0) && (
          <p className="text-gray-500 text-sm">No source videos yet. Upload one below.</p>
        )}
      </div>

      {/* Add Video Form */}
      <div className="bg-gray-900 rounded-lg p-4 mb-6">
        <h3 className="text-sm font-semibold mb-3 text-gray-300">Add Video</h3>
        <div className="flex gap-3 items-center flex-wrap">
          <input ref={fileRef} type="file" accept="video/*" className="text-sm flex-1 min-w-[200px]" />
          <select
            value={cameraRole}
            onChange={(e) => setCameraRole(e.target.value)}
            className="bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm"
          >
            {CAMERA_ROLES.map(role => (
              <option key={role} value={role}>{role}</option>
            ))}
          </select>
          <input
            type="text"
            value={speakerLabel}
            onChange={(e) => setSpeakerLabel(e.target.value)}
            placeholder="Speaker label (optional)"
            className="bg-gray-800 border border-gray-700 rounded px-3 py-2 text-sm w-48"
          />
          <button
            onClick={handleUpload}
            disabled={uploadMutation.isPending}
            className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium"
          >
            {uploadMutation.isPending ? 'Uploading...' : 'Upload'}
          </button>
        </div>
        {uploadMutation.isError && (
          <p className="text-red-400 text-sm mt-2">Upload failed: {uploadMutation.error?.message}</p>
        )}
      </div>

      {/* Start Processing */}
      {canStart && (
        <div className="mb-6">
          <button
            onClick={() => startMutation.mutate()}
            disabled={startMutation.isPending}
            className="bg-green-600 hover:bg-green-500 disabled:opacity-50 px-5 py-2 rounded text-sm font-medium"
          >
            {startMutation.isPending ? 'Starting...' : 'Start Processing'}
          </button>
          {startMutation.isError && (
            <p className="text-red-400 text-sm mt-2">Failed to start: {startMutation.error?.message}</p>
          )}
        </div>
      )}

      {/* Clips by Speaker */}
      {session.status === 'complete' && (
        <div className="mb-6">
          <div className="flex items-center justify-between mb-3">
            <h2 className="text-lg font-semibold">Clips by Speaker</h2>
            <button
              onClick={handleExport}
              className="bg-indigo-600 hover:bg-indigo-500 px-4 py-2 rounded text-sm font-medium"
            >
              Export
            </button>
          </div>
          {Object.keys(clipsBySpeaker).length === 0 ? (
            <p className="text-gray-500 text-sm">No clips yet.</p>
          ) : (
            Object.entries(clipsBySpeaker).map(([speaker, speakerClips]) => (
              <div key={speaker} className="mb-4">
                <h3 className="text-sm font-semibold text-gray-300 mb-2">{speaker}</h3>
                <div className="grid gap-2">
                  {speakerClips.map(clip => (
                    <div key={clip.id} className="bg-gray-900 rounded-lg p-3 flex justify-between items-center">
                      <div>
                        <span className="font-medium text-sm">{clip.title || clip.id}</span>
                        {clip.start_time != null && clip.end_time != null && (
                          <span className="text-xs text-gray-400 ml-2">
                            {Math.round(clip.start_time)}s - {Math.round(clip.end_time)}s
                          </span>
                        )}
                      </div>
                      <span className="text-xs text-gray-400">{clip.status}</span>
                    </div>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>
      )}
    </div>
  );
}
