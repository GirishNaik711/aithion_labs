import { useState } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import {
  getVideo, getWorkflowStatus, getVideoClips, getTranscript,
  submitReview, approveClip, rejectClip, updateClip, getClipVariants,
  navigateBack, returnFromNavigation, exportStageData, importStageData,
} from '../lib/api';

export default function VideoPage() {
  const { videoId } = useParams();
  const queryClient = useQueryClient();

  const [showReturnModal, setShowReturnModal] = useState(false);

  const { data: video } = useQuery({
    queryKey: ['video', videoId],
    queryFn: () => getVideo(videoId),
  });

  const { data: workflow } = useQuery({
    queryKey: ['workflow', videoId],
    queryFn: () => getWorkflowStatus(videoId),
    refetchInterval: 3000,
  });

  const { data: clips = [] } = useQuery({
    queryKey: ['clips', videoId],
    queryFn: () => getVideoClips(videoId),
    refetchInterval: 5000,
  });

  // Poll for the transcript while we are at the transcript review stage and
  // the text hasn't arrived yet (transcript_text is written by the TRANSCRIBE processor).
  const { data: transcript, isLoading: transcriptLoading } = useQuery({
    queryKey: ['transcript', videoId],
    queryFn: () => getTranscript(videoId),
    refetchInterval: (query) => {
      // Keep polling every 3s until we have transcript text
      const text = query.state.data?.text;
      return text ? false : 3000;
    },
  });

  const reviewMut = useMutation({
    mutationFn: ({ workflowId, data }) => submitReview(workflowId, data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workflow', videoId] });
      queryClient.invalidateQueries({ queryKey: ['clips', videoId] });
      queryClient.invalidateQueries({ queryKey: ['transcript', videoId] });
    },
  });

  const approveMut = useMutation({
    mutationFn: approveClip,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  });

  const rejectMut = useMutation({
    mutationFn: rejectClip,
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['clips', videoId] }),
  });

  const navigateBackMut = useMutation({
    mutationFn: (targetStage) => navigateBack(workflow.workflow_id, targetStage),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workflow', videoId] });
    },
  });

  const returnMut = useMutation({
    mutationFn: (rerunDownstream) => returnFromNavigation(workflow.workflow_id, rerunDownstream),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['workflow', videoId] });
      queryClient.invalidateQueries({ queryKey: ['clips', videoId] });
    },
  });

  const handleReview = (action) => {
    if (!workflow?.workflow_id) return;
    reviewMut.mutate({ workflowId: workflow.workflow_id, data: { action } });
  };

  const currentStage = workflow?.current_stage || '';
  const isAwaiting = workflow?.status === 'awaiting_review';

  return (
    <div>
      <Link to={video ? `/projects/${video.project_id}` : '/'} className="text-sm text-indigo-400 hover:underline">
        ← Back to Project
      </Link>
      <h1 className="text-2xl font-bold mt-2 mb-2">{video?.filename || 'Loading...'}</h1>

      {video && (
        <p className="text-sm text-gray-400 mb-6">
          {video.duration ? `${Math.round(video.duration)}s (${(video.duration / 60).toFixed(1)} min)` : ''}
          {video.width && video.height ? ` • ${video.width}×${video.height}` : ''}
          {video.codec ? ` • ${video.codec}` : ''}
        </p>
      )}

      {/* Workflow Status */}
      {workflow && (
        <WorkflowPanel
          workflow={workflow}
          onReview={handleReview}
          reviewing={reviewMut.isPending}
          onNavigateBack={(stage) => navigateBackMut.mutate(stage)}
          returnStage={workflow?.return_stage}
          onReturn={() => setShowReturnModal(true)}
        />
      )}

      {/* Return-from-navigation confirmation modal */}
      {showReturnModal && workflow && (
        <ReturnFromNavigationModal
          workflow={workflow}
          onConfirm={(rerun) => {
            returnMut.mutate(rerun, {
              onSuccess: () => setShowReturnModal(false),
            });
          }}
          onCancel={() => setShowReturnModal(false)}
          isPending={returnMut.isPending}
        />
      )}

      {/* Stage-specific review content */}
      {isAwaiting && currentStage === 'review_transcription' && (
        <TranscriptReview transcript={transcript} isLoading={transcriptLoading} />
      )}

      {isAwaiting && currentStage === 'review_clips' && (
        <ClipSelectionReview
          clips={clips}
          onApprove={(id) => approveMut.mutate(id)}
          onReject={(id) => rejectMut.mutate(id)}
          videoId={videoId}
          queryClient={queryClient}
        />
      )}

      {isAwaiting && currentStage === 'review_content' && (
        <ContentReview
          clips={clips.filter(c => c.status === 'approved')}
          queryClient={queryClient}
          videoId={videoId}
        />
      )}

      {isAwaiting && currentStage === 'review_output' && (
        <OutputReview clips={clips.filter(c => ['rendered', 'approved'].includes(c.status))} />
      )}

      {/* Always show transcript if available and not in transcript review */}
      {!isAwaiting && transcript?.text && (
        <div className="bg-gray-900 rounded-lg p-4 mb-6">
          <h2 className="font-semibold mb-2">Transcript</h2>
          <p className="text-sm text-gray-300 max-h-40 overflow-y-auto whitespace-pre-wrap">
            {transcript.text}
          </p>
        </div>
      )}

      {/* Always show clips summary if not in a clip review stage */}
      {!isAwaiting && clips.length > 0 && (
        <div className="mb-6">
          <h2 className="font-semibold mb-3">Clips ({clips.length})</h2>
          <div className="grid gap-3">
            {clips.map(clip => (
              <ClipCard key={clip.id} clip={clip} compact />
            ))}
          </div>
        </div>
      )}

      {/* Completed state */}
      {workflow?.status === 'completed' && (
        <div className="bg-green-900/30 border border-green-700 rounded-lg p-4 mb-6">
          <h2 className="font-semibold text-green-400 mb-2">✓ Workflow Complete</h2>
          <p className="text-sm text-gray-300">
            FCPXML and clip variants have been exported. Check the project exports folder.
          </p>
        </div>
      )}

      {workflow?.status === 'failed' && (
        <div className="bg-red-900/30 border border-red-700 rounded-lg p-4 mb-6">
          <h2 className="font-semibold text-red-400 mb-2">✗ Workflow Failed</h2>
          <p className="text-sm text-gray-300">
            Stage <strong>{currentStage}</strong> failed. Check server logs for details.
          </p>
        </div>
      )}
    </div>
  );
}


// ============================================================
// Workflow Progress Panel
// ============================================================

const HUMAN_REVIEW_STAGES = ['review_transcription', 'review_clips', 'review_content', 'review_output'];

function WorkflowPanel({ workflow, onReview, reviewing, onNavigateBack, returnStage, onReturn }) {
  const stageColors = {
    completed: 'bg-green-900 text-green-300',
    running: 'bg-blue-900 text-blue-300 animate-pulse',
    awaiting_review: 'bg-yellow-900 text-yellow-300',
    pending: 'bg-gray-800 text-gray-500',
    failed: 'bg-red-900 text-red-300',
  };

  const statusLabels = {
    running: '⏳ Processing...',
    awaiting_review: '⏸ Awaiting Your Review',
    completed: '✓ Completed',
    failed: '✗ Failed',
  };

  return (
    <div className="bg-gray-900 rounded-lg p-4 mb-6">
      <div className="flex items-center justify-between mb-3">
        <h2 className="font-semibold">
          Workflow — <span className="text-indigo-400">{workflow.current_stage?.replace(/_/g, ' ')}</span>
        </h2>
        <span className={`text-xs px-2 py-1 rounded ${stageColors[workflow.status] || ''}`}>
          {statusLabels[workflow.status] || workflow.status}
        </span>
      </div>

      {/* Stage progress — completed human review stages are clickable when awaiting review */}
      <div className="flex flex-wrap gap-1 mb-4">
        {workflow.steps?.map(step => {
          const isClickable =
            HUMAN_REVIEW_STAGES.includes(step.stage) &&
            step.status === 'completed' &&
            workflow.status === 'awaiting_review' &&
            step.stage !== workflow.current_stage;

          if (isClickable) {
            return (
              <button
                key={step.stage}
                onClick={() => onNavigateBack(step.stage)}
                title="Click to revisit this stage"
                className={`text-xs px-2 py-1 rounded cursor-pointer hover:ring-2 hover:ring-indigo-400 ${stageColors[step.status] || 'bg-gray-800 text-gray-500'}`}
              >
                {step.stage.replace(/_/g, ' ')}
              </button>
            );
          }

          return (
            <span
              key={step.stage}
              className={`text-xs px-2 py-1 rounded ${stageColors[step.status] || 'bg-gray-800 text-gray-500'}`}
            >
              {step.stage.replace(/_/g, ' ')}
            </span>
          );
        })}
      </div>

      {/* Review / return button section */}
      {workflow.status === 'awaiting_review' && (
        <div className="border-t border-gray-800 pt-3">
          {returnStage ? (
            <>
              <div className="bg-indigo-900/40 border border-indigo-700 rounded px-3 py-2 mb-3">
                <p className="text-sm text-indigo-300">
                  Viewing previous stage. Make your edits, then click Return.
                </p>
              </div>
              <button
                onClick={onReturn}
                className="bg-indigo-600 hover:bg-indigo-500 px-6 py-2 rounded text-sm font-medium"
              >
                Return to {returnStage.replace(/_/g, ' ')}
              </button>
            </>
          ) : (
            <>
              <p className="text-sm text-yellow-300 mb-3">
                Review the content below, then approve to continue the pipeline.
              </p>
              <button
                onClick={() => onReview('approve')}
                disabled={reviewing}
                className="bg-green-600 hover:bg-green-500 disabled:opacity-50 px-6 py-2 rounded text-sm font-medium"
              >
                {reviewing ? 'Submitting...' : '✓ Approve & Continue'}
              </button>
            </>
          )}
        </div>
      )}
    </div>
  );
}


// ============================================================
// Review: Transcription
// ============================================================

function TranscriptReview({ transcript, isLoading }) {
  return (
    <div className="bg-gray-900 border border-yellow-800 rounded-lg p-4 mb-6">
      <h2 className="font-semibold text-yellow-300 mb-1">Review Transcription</h2>
      <p className="text-xs text-gray-400 mb-3">
        Verify the AI-generated transcript is accurate. Approve to continue to face detection and clip recommendation.
      </p>

      {isLoading && !transcript?.text ? (
        // Initial loading skeleton before any data arrives
        <div className="bg-gray-800 rounded p-3 space-y-2">
          <div className="h-3 bg-gray-700 rounded animate-pulse w-full" />
          <div className="h-3 bg-gray-700 rounded animate-pulse w-5/6" />
          <div className="h-3 bg-gray-700 rounded animate-pulse w-4/6" />
          <p className="text-xs text-gray-500 mt-2">Loading transcript...</p>
        </div>
      ) : transcript?.text ? (
        <div className="bg-gray-800 rounded p-3 max-h-96 overflow-y-auto">
          <p className="text-sm text-gray-200 whitespace-pre-wrap leading-relaxed">
            {transcript.text}
          </p>
        </div>
      ) : (
        // Transcript stage reached but text is still null — keep polling
        <div className="bg-gray-800 rounded p-3 space-y-2">
          <div className="h-3 bg-gray-700 rounded animate-pulse w-full" />
          <div className="h-3 bg-gray-700 rounded animate-pulse w-5/6" />
          <div className="h-3 bg-gray-700 rounded animate-pulse w-4/6" />
          <p className="text-xs text-gray-500 mt-2">Waiting for transcript to finish processing...</p>
        </div>
      )}

      {transcript?.language && (
        <p className="text-xs text-gray-500 mt-2">Language detected: {transcript.language}</p>
      )}
    </div>
  );
}


// ============================================================
// Review: Clip Selection
// ============================================================

function ClipSelectionReview({ clips, onApprove, onReject, videoId, queryClient }) {
  const pendingClips = clips.filter(c => c.status === 'pending');
  const approvedClips = clips.filter(c => c.status === 'approved');
  const rejectedClips = clips.filter(c => c.status === 'rejected');

  return (
    <div className="bg-gray-900 border border-yellow-800 rounded-lg p-4 mb-6">
      <h2 className="font-semibold text-yellow-300 mb-1">Review Recommended Clips</h2>
      <p className="text-xs text-gray-400 mb-3">
        The AI recommended {clips.length} clips. Approve the ones you want to keep, reject the rest.
        At least 1 clip must be approved before continuing.
      </p>

      <div className="flex gap-4 mb-4 text-sm">
        <span className="text-gray-400">Total: {clips.length}</span>
        <span className="text-green-400">Approved: {approvedClips.length}</span>
        <span className="text-red-400">Rejected: {rejectedClips.length}</span>
        <span className="text-yellow-400">Pending: {pendingClips.length}</span>
      </div>

      <ExportImportBar videoId={videoId} queryClient={queryClient} />

      <div className="grid gap-3">
        {clips.map(clip => (
          <div
            key={clip.id}
            className={`bg-gray-800 rounded-lg p-4 border ${
              clip.status === 'approved' ? 'border-green-700' :
              clip.status === 'rejected' ? 'border-red-700 opacity-50' :
              'border-gray-700'
            }`}
          >
            <div className="flex justify-between items-start mb-2">
              <div>
                <p className="text-sm font-medium">
                  {formatTime(clip.start_time)} → {formatTime(clip.end_time)}
                  <span className="text-gray-500 ml-2">({clip.duration?.toFixed(1)}s)</span>
                </p>
              </div>
              {clip.status === 'approved' ? (
                <button
                  onClick={() => onReject(clip.id)}
                  className="text-xs px-2 py-1 rounded bg-green-900 text-green-300 cursor-pointer hover:bg-green-800 hover:ring-1 hover:ring-red-500 transition-colors"
                  title="Click to reject"
                >
                  approved
                </button>
              ) : clip.status === 'rejected' ? (
                <button
                  onClick={() => onApprove(clip.id)}
                  className="text-xs px-2 py-1 rounded bg-red-900 text-red-300 cursor-pointer hover:bg-red-800 hover:ring-1 hover:ring-green-500 transition-colors"
                  title="Click to approve"
                >
                  rejected
                </button>
              ) : (
                <span className="text-xs px-2 py-1 rounded bg-gray-700 text-gray-300">
                  {clip.status}
                </span>
              )}
            </div>

            {clip.suggested_hook && (
              <p className="text-sm text-indigo-300 mb-2">
                <span className="text-gray-500">Hook: </span>{clip.suggested_hook}
              </p>
            )}

            {clip.status === 'pending' && (
              <div className="flex gap-2 mt-2">
                <button
                  onClick={() => onApprove(clip.id)}
                  className="bg-green-700 hover:bg-green-600 px-4 py-1.5 rounded text-xs font-medium"
                >
                  ✓ Approve
                </button>
                <button
                  onClick={() => onReject(clip.id)}
                  className="bg-red-700 hover:bg-red-600 px-4 py-1.5 rounded text-xs font-medium"
                >
                  ✗ Reject
                </button>
              </div>
            )}
          </div>
        ))}
      </div>
    </div>
  );
}


// ============================================================
// Review: Content (Hooks & Captions)
// ============================================================

function ContentReview({ clips, queryClient, videoId }) {
  return (
    <div className="bg-gray-900 border border-yellow-800 rounded-lg p-4 mb-6">
      <h2 className="font-semibold text-yellow-300 mb-1">Review Hooks & Captions</h2>
      <p className="text-xs text-gray-400 mb-3">
        Review and optionally edit the AI-generated hooks and captions for {clips.length} approved clip(s).
        These will be burned onto the rendered variants.
      </p>

      <ExportImportBar videoId={videoId} queryClient={queryClient} />

      {clips.length === 0 ? (
        <p className="text-sm text-gray-500 italic">No approved clips found.</p>
      ) : (
        <div className="grid gap-4">
          {clips.map(clip => (
            // Key includes whether hook/caption data has arrived so the component
            // remounts with correct useState initial values once the GENERATE_CAPTIONS
            // and GENERATE_HOOKS processors have finished writing to the DB.
            <ContentClipCard
              key={`${clip.id}-${clip.suggested_caption ? '1' : '0'}-${clip.suggested_hook ? '1' : '0'}`}
              clip={clip}
              queryClient={queryClient}
              videoId={videoId}
            />
          ))}
        </div>
      )}
    </div>
  );
}

function ContentClipCard({ clip, queryClient, videoId }) {
  const [editHook, setEditHook] = useState(clip.hook_edited || clip.suggested_hook || '');
  const [editCaption, setEditCaption] = useState(clip.suggested_caption || '');
  const [dirty, setDirty] = useState(false);

  const saveMut = useMutation({
    mutationFn: () => updateClip(clip.id, {
      hook_edited: editHook,
      suggested_caption: editCaption,
    }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['clips', videoId] });
      setDirty(false);
    },
  });

  return (
    <div className="bg-gray-800 rounded-lg p-4">
      <p className="text-sm font-medium mb-3">
        {formatTime(clip.start_time)} → {formatTime(clip.end_time)}
        <span className="text-gray-500 ml-2">({clip.duration?.toFixed(1)}s)</span>
      </p>

      <div className="mb-3">
        <label className="text-xs text-gray-400 block mb-1">Hook</label>
        <input
          className="bg-gray-700 rounded px-3 py-2 w-full text-sm"
          value={editHook}
          onChange={e => { setEditHook(e.target.value); setDirty(true); }}
        />
      </div>

      <div className="mb-3">
        <label className="text-xs text-gray-400 block mb-1">Caption</label>
        <textarea
          className="bg-gray-700 rounded px-3 py-2 w-full text-sm h-20 resize-none"
          value={editCaption}
          onChange={e => { setEditCaption(e.target.value); setDirty(true); }}
        />
      </div>

      <button
        onClick={() => saveMut.mutate()}
        disabled={saveMut.isPending || !dirty}
        className={`px-3 py-1.5 rounded text-xs font-medium ${
          dirty
            ? 'bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50'
            : 'bg-green-900/50 text-green-400 cursor-default'
        }`}
      >
        {saveMut.isPending ? 'Saving...' : dirty ? 'Save Changes' : '✓ Saved'}
      </button>
    </div>
  );
}


// ============================================================
// Review: Output (Rendered Variants)
// ============================================================

function OutputReview({ clips }) {
  return (
    <div className="bg-gray-900 border border-yellow-800 rounded-lg p-4 mb-6">
      <h2 className="font-semibold text-yellow-300 mb-1">Review Final Output</h2>
      <p className="text-xs text-gray-400 mb-3">
        Review the rendered clip variants below. Approve to generate the final FCPXML export.
      </p>

      {clips.length === 0 ? (
        <p className="text-sm text-gray-500 italic">No rendered clips found.</p>
      ) : (
        <div className="grid gap-4">
          {clips.map(clip => (
            <OutputClipCard key={clip.id} clip={clip} />
          ))}
        </div>
      )}
    </div>
  );
}

function OutputClipCard({ clip }) {
  const { data: variants = [] } = useQuery({
    queryKey: ['variants', clip.id],
    queryFn: () => getClipVariants(clip.id),
  });

  return (
    <div className="bg-gray-800 rounded-lg p-4">
      <p className="text-sm font-medium mb-2">
        {formatTime(clip.start_time)} → {formatTime(clip.end_time)}
        <span className="text-gray-500 ml-2">({clip.duration?.toFixed(1)}s)</span>
        <span className={`ml-2 text-xs px-2 py-0.5 rounded ${
          clip.status === 'rendered' ? 'bg-blue-900 text-blue-300' : 'bg-gray-700 text-gray-300'
        }`}>
          {clip.status}
        </span>
      </p>

      {clip.suggested_hook && (
        <p className="text-sm text-indigo-300 mb-2">
          <span className="text-gray-500">Hook: </span>
          {clip.hook_edited || clip.suggested_hook}
        </p>
      )}

      {variants.length > 0 ? (
        <div className="grid grid-cols-2 md:grid-cols-3 gap-2 mt-2">
          {variants.map(v => (
            <div key={v.id} className="bg-gray-700 rounded p-2">
              <p className="text-xs font-medium">{v.variant_type.replace(/_/g, ' ')}</p>
              <p className="text-xs text-gray-400">{v.output_width}×{v.output_height}</p>
              <p className="text-xs text-gray-500">v{v.version || 1}</p>
              {v.captioned_clip_path && (
                <p className="text-xs text-green-400 mt-1">✓ captioned</p>
              )}
              {!v.captioned_clip_path && v.raw_clip_path && (
                <p className="text-xs text-gray-500 mt-1">raw only</p>
              )}
            </div>
          ))}
        </div>
      ) : (
        <p className="text-xs text-gray-500 mt-2">No variants rendered yet.</p>
      )}
    </div>
  );
}


// ============================================================
// Return-from-Navigation Modal
// ============================================================

function ReturnFromNavigationModal({ workflow, onConfirm, onCancel, isPending }) {
  const currentStage = workflow.current_stage;
  const returnStage = workflow.return_stage;

  // Consequence messages by stage
  const consequences = {
    review_transcription: 'Face detection, clip recommendations, hooks, and captions may become outdated.',
    review_clips: 'Hooks and captions for changed clips won\'t be regenerated.',
    review_content: 'Rendered variants may not reflect your caption/hook edits.',
  };

  // Calculate downstream auto stages between current position and the return target
  const stageOrder = [
    'ingest', 'transcribe', 'review_transcription', 'detect_faces',
    'recommend_clips', 'review_clips', 'generate_hooks', 'generate_captions',
    'review_content', 'render_variants', 'review_output', 'export', 'complete',
  ];
  const currentIdx = stageOrder.indexOf(currentStage);
  const returnIdx = stageOrder.indexOf(returnStage);
  const betweenStages = stageOrder.slice(currentIdx + 1, returnIdx);

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-gray-900 border border-gray-700 rounded-lg p-6 max-w-md w-full mx-4">
        <h3 className="text-lg font-semibold mb-3">Return to {returnStage?.replace(/_/g, ' ')}</h3>

        {betweenStages.length > 0 && (
          <>
            <p className="text-sm text-gray-300 mb-2">The following stages will need to re-run:</p>
            <ul className="text-sm text-gray-400 mb-3 list-disc list-inside">
              {betweenStages.map(s => <li key={s}>{s.replace(/_/g, ' ')}</li>)}
            </ul>
            <p className="text-sm text-yellow-300 mb-4">
              It's recommended to re-run so your changes are reflected downstream.
            </p>
          </>
        )}

        {consequences[currentStage] && (
          <p className="text-xs text-gray-500 mb-4">
            If you skip re-run: {consequences[currentStage]}
          </p>
        )}

        <div className="flex flex-col gap-2">
          {betweenStages.length > 0 && (
            <button
              onClick={() => onConfirm(true)}
              disabled={isPending}
              className="bg-indigo-600 hover:bg-indigo-500 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium w-full"
            >
              {isPending ? 'Processing...' : 'Re-run Stages (Recommended)'}
            </button>
          )}
          <button
            onClick={() => onConfirm(false)}
            disabled={isPending}
            className="bg-gray-700 hover:bg-gray-600 disabled:opacity-50 px-4 py-2 rounded text-sm font-medium w-full"
          >
            {isPending ? 'Processing...' : betweenStages.length > 0 ? 'Skip Re-run' : 'Return Now'}
          </button>
          <button
            onClick={onCancel}
            disabled={isPending}
            className="text-gray-400 hover:text-gray-300 px-4 py-2 rounded text-sm w-full"
          >
            Cancel
          </button>
        </div>
      </div>
    </div>
  );
}


// ============================================================
// Export / Import Bar
// ============================================================

function ExportImportBar({ videoId, queryClient }) {
  const [feedback, setFeedback] = useState(null);

  const handleExport = async () => {
    try {
      const data = await exportStageData(videoId);
      const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = `stage-data-${videoId}.json`;
      a.click();
      URL.revokeObjectURL(url);
      setFeedback({ type: 'success', text: `Exported ${data.clip_count} clips` });
      setTimeout(() => setFeedback(null), 3000);
    } catch {
      setFeedback({ type: 'error', text: 'Export failed' });
      setTimeout(() => setFeedback(null), 3000);
    }
  };

  const handleImport = () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.json';
    input.onchange = async (e) => {
      const file = e.target.files[0];
      if (!file) return;
      try {
        const text = await file.text();
        const parsed = JSON.parse(text);
        const importPayload = { clips: parsed.clips || [], match_strategy: 'timestamp' };
        const result = await importStageData(videoId, importPayload);
        queryClient.invalidateQueries({ queryKey: ['clips', videoId] });
        setFeedback({ type: 'success', text: `Imported: ${result.updated} updated, ${result.created} created` });
        setTimeout(() => setFeedback(null), 3000);
      } catch {
        setFeedback({ type: 'error', text: 'Import failed — check file format' });
        setTimeout(() => setFeedback(null), 3000);
      }
    };
    input.click();
  };

  return (
    <div className="flex items-center gap-2 mb-3">
      <button onClick={handleExport} className="bg-gray-700 hover:bg-gray-600 px-3 py-1.5 rounded text-xs font-medium">
        Export Stage Data
      </button>
      <button onClick={handleImport} className="bg-gray-700 hover:bg-gray-600 px-3 py-1.5 rounded text-xs font-medium">
        Import Stage Data
      </button>
      {feedback && (
        <span className={`text-xs ${feedback.type === 'success' ? 'text-green-400' : 'text-red-400'}`}>
          {feedback.text}
        </span>
      )}
    </div>
  );
}


// ============================================================
// Shared Components
// ============================================================

function ClipCard({ clip, compact }) {
  return (
    <div className={`bg-gray-900 rounded-lg p-3 border ${
      clip.status === 'approved' ? 'border-green-800' :
      clip.status === 'rendered' ? 'border-blue-800' :
      clip.status === 'rejected' ? 'border-red-800 opacity-50' :
      'border-gray-800'
    }`}>
      <div className="flex justify-between items-center">
        <p className="text-sm">
          {formatTime(clip.start_time)} → {formatTime(clip.end_time)}
          <span className="text-gray-500 ml-2">({clip.duration?.toFixed(1)}s)</span>
        </p>
        <span className="text-xs text-gray-400">{clip.status}</span>
      </div>
      {!compact && clip.suggested_hook && (
        <p className="text-sm text-indigo-300 mt-1">{clip.suggested_hook}</p>
      )}
    </div>
  );
}

function formatTime(seconds) {
  if (!seconds && seconds !== 0) return '--:--';
  const m = Math.floor(seconds / 60);
  const s = Math.floor(seconds % 60);
  return `${m}:${s.toString().padStart(2, '0')}`;
}
