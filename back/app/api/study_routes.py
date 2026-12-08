"""Thin study/practice HTTP dispatch; services own validation and transactions."""
from urllib.parse import parse_qs
from back.app.services.study import StudyService
from back.app.services.practice import PracticeService


def dispatch(store, method, parsed, data=None):
    path=parsed.path
    if not (path=='/api/study' or path.startswith('/api/study/') or path=='/api/practice' or path.startswith('/api/practice/')):
        return None
    study=StudyService(store); practice=PracticeService(store)
    try:
        if method=='GET':
            query=parse_qs(parsed.query,keep_blank_values=True)
            if path in ('/api/study/stats', '/api/study/export'):
                if parsed.query: raise ValueError('Unknown study query parameter')
                from back.app.services.study_progress import StudyProgressService
                progress = StudyProgressService(store)
                return 200, progress.stats() if path.endswith('/stats') else progress.export()
            if path=='/api/study':
                if query: raise ValueError('Unknown study query parameter')
                return 200,study.bootstrap()
            if path=='/api/practice':
                if set(query)-{'knowledge_id','scope'}: raise ValueError('Unknown practice query parameter')
                mode=query.get('scope')
                if mode not in (None,['all']): raise ValueError('scope must be all')
                if mode is not None and 'knowledge_id' in query: raise ValueError('scope all cannot be combined with knowledge_id')
                ids=query.get('knowledge_id')
                if ids==['']: ids=[]
                elif ids is not None and (any(not i.strip() for i in ids) or len(set(ids))!=len(ids)):
                    raise ValueError('knowledge_id must be unique; blank cannot be mixed')
                return 200,practice.bootstrap(ids,scope_all=mode is not None)
            if len(parts_:=path.split('/'))==6 and parts_[1:4]==['api','practice','questions'] and parts_[4] and parts_[5]=='journal':
                if query: raise ValueError('Unknown practice query parameter')
                return 200,practice.journal(parts_[4])
            if path=='/api/practice/mistakes':
                if query: raise ValueError('Unknown practice query parameter')
                return 200,practice.mistakes()
        if method=='POST':
            if parsed.query: raise ValueError('POST query parameters are not supported')
            parts=path.split('/')
            if len(parts)==6 and parts[1:4]==['api','study','knowledge'] and parts[4]:
                kid,action=parts[4:6]
                if action=='content': return 200,study.save_content(kid,data)
                if action=='record': return 200,study.save_record(kid,data)
                if action=='learned':
                    if data!={}: raise ValueError('learned request must be an empty object')
                    return 200,study.mark_today(kid)
            if path=='/api/practice/plan': return 200,practice.save_plan(data)
            if path=='/api/practice/questions': return 201,practice.save_question(None,data)
            if len(parts) in (5,6) and parts[1:4]==['api','practice','questions'] and parts[4]:
                if len(parts)==5: return 200,practice.save_question(parts[4],data)
                if parts[5]=='draft': return 200,practice.save_draft(parts[4],data)
                if parts[5]=='submit': return 200,practice.submit(parts[4],data)
                if parts[5]=='journal': return 200,practice.save_journal(parts[4],data)
                if parts[5]=='grade': return 200,practice.grade(parts[4],data)
        raise KeyError('Unknown study route')
    except KeyError:
        # Only domain missing-ID errors become 404; implementation errors remain 500.
        from back.app.api.server import NotFoundError
        raise NotFoundError() from None
