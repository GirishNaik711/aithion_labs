import asyncio
import logging
from fastapi import BackgroundTasks

logger = logging.getLogger(__name__)


def start_workflow_background(background_tasks: BackgroundTasks, source_video_id: str, workflow_id: str):
    background_tasks.add_task(_run_async, source_video_id, workflow_id)


def resume_workflow_background(background_tasks: BackgroundTasks, workflow_id: str):
    background_tasks.add_task(_resume_async, workflow_id)


def _run_async(source_video_id: str, workflow_id: str):
    from backend.services.workflow.task_runner import run_workflow
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(run_workflow(source_video_id, workflow_id))
    except Exception as e:
        logger.error(f"Background workflow failed: {e}", exc_info=True)
    finally:
        _shutdown_loop(loop)


def _resume_async(workflow_id: str):
    from backend.services.workflow.task_runner import resume_workflow
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(resume_workflow(workflow_id))
    except Exception as e:
        logger.error(f"Background resume failed: {e}", exc_info=True)
    finally:
        _shutdown_loop(loop)


def rerun_stages_background(background_tasks: BackgroundTasks, source_video_id: str, workflow_id: str, stop_at_stage: str):
    background_tasks.add_task(_rerun_async, source_video_id, workflow_id, stop_at_stage)


def _rerun_async(source_video_id: str, workflow_id: str, stop_at_stage: str):
    from backend.services.workflow.task_runner import run_stage_range
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    try:
        loop.run_until_complete(run_stage_range(source_video_id, workflow_id, stop_at_stage))
    except Exception as e:
        logger.error(f"Background rerun failed: {e}", exc_info=True)
    finally:
        _shutdown_loop(loop)


def start_session_coordinator_background(background_tasks: BackgroundTasks, session_id: str):
    background_tasks.add_task(_run_session_coordinator_async, session_id)


def _run_session_coordinator_async(session_id: str):
    from backend.services.workflow.session_coordinator import coordinate_session
    from backend.database import SessionLocal
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)
    db = SessionLocal()
    try:
        loop.run_until_complete(coordinate_session(session_id, db))
    except Exception as e:
        logger.error(f"Background session coordinator failed: {e}", exc_info=True)
    finally:
        db.close()
        _shutdown_loop(loop)


def _shutdown_loop(loop: asyncio.AbstractEventLoop):
    """Cancel pending tasks and drain async-gen finalizers before closing.

    Without this, httpx AsyncClient connection-pool teardown tasks are still
    scheduled when loop.close() is called, causing:
        RuntimeError: Event loop is closed
    """
    try:
        # Cancel every task that is still pending
        pending = asyncio.all_tasks(loop)
        if pending:
            for task in pending:
                task.cancel()
            # Let cancelled tasks run their CancelledError handlers
            loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
        # Flush async-generator finalizers
        loop.run_until_complete(loop.shutdown_asyncgens())
        # Drain the default thread-pool executor
        loop.run_until_complete(loop.shutdown_default_executor())
    except Exception:
        pass
    finally:
        try:
            loop.close()
        except RuntimeError:
            pass