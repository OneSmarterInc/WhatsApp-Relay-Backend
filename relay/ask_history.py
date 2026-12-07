"""Private saved Ask turns; source access always revalidated against live messages."""
import json
from django.core.serializers.json import DjangoJSONEncoder
from django.shortcuts import get_object_or_404
from django.db.models import Q
from rest_framework.views import APIView
from rest_framework.response import Response
from rest_framework.exceptions import ValidationError
from .models import AskHistory, Message
from .semantic import content_hash

MISSING = 'I could not find enough evidence in the imported messages within this scope to answer reliably. Try another project or a more specific question.'


def save_answer(user, question, topic, chat, scope, result):
    if not result.get('grounded') or not result.get('results'):
        known = result.get('answer_mode') in ('no_relevant_messages', 'insufficient_evidence')
        result = dict(result, answer=result['answer'] if known else MISSING, results=[], grounded=False, answer_mode=result['answer_mode'] if known else 'insufficient_evidence', count=0)
    payload = json.loads(json.dumps(result, cls=DjangoJSONEncoder))
    ids = [r['id'] for r in payload.get('results', [])]
    live = {str(m.pk): m for m in Message.objects.filter(chat__owner=user, pk__in=ids)}
    hashes = {key: content_hash(m) for key, m in live.items()}
    valid = set(ids) == set(hashes) and all(
        row['sender'] == live[row['id']].sender and row['text'] == live[row['id']].text[row.get('excerpt_start', 0):row.get('excerpt_end', len(live[row['id']].text))]
        for row in payload.get('results', [])
    )
    if not valid:
        payload = dict(answer=MISSING, results=[], grounded=False, answer_mode='insufficient_evidence', count=0)
        hashes = {}
    record = AskHistory.objects.create(owner=user, question=question.strip(), topic_id=topic or '', chat_id=str(chat or ''), scope_name=scope[:200], payload=payload, source_hashes=hashes)
    return dict(payload, history_id=str(record.pk))


def history_item(record):
    current = {str(m.pk): content_hash(m) for m in Message.objects.filter(chat__owner=record.owner, pk__in=record.source_hashes)}
    valid = current == record.source_hashes
    payload = record.payload if valid else {'answer':'Sources for this saved answer were changed or deleted. Ask again using your current messages.', 'results':[], 'grounded':False, 'answer_mode':'sources_unavailable', 'count':0}
    return {'id':str(record.pk), 'question':record.question, 'topic_id':record.topic_id, 'chat_id':record.chat_id, 'scope_name':record.scope_name, 'created_at':record.created_at, 'response':payload}


class History(APIView):
    def get(self, request):
        try: offset = int(request.query_params.get('offset', '0'))
        except ValueError: raise ValidationError('Invalid history offset.')
        if not 0 <= offset <= 100000: raise ValidationError('Invalid history offset.')
        records = list(AskHistory.objects.filter(owner=request.user)[offset:offset+21])
        return Response({'results':[history_item(row) for row in records[:20]], 'has_more':len(records)>20})


class HistoryDetail(APIView):
    def delete(self, request, pk):
        get_object_or_404(AskHistory, owner=request.user, pk=pk).delete()
        return Response(status=204)


class SourceContext(APIView):
    def get(self, request, pk):
        focus = get_object_or_404(Message.objects.select_related('chat'), pk=pk, chat__owner=request.user)
        rows = Message.objects.filter(chat=focus.chat, chat__owner=request.user)
        before = Q(timestamp__lt=focus.timestamp) | Q(timestamp=focus.timestamp, source_line__lt=focus.source_line) | Q(timestamp=focus.timestamp, source_line=focus.source_line, pk__lt=focus.pk)
        after = Q(timestamp__gt=focus.timestamp) | Q(timestamp=focus.timestamp, source_line__gt=focus.source_line) | Q(timestamp=focus.timestamp, source_line=focus.source_line, pk__gt=focus.pk)
        previous = list(rows.filter(before).order_by('-timestamp','-source_line','-pk')[:3])
        following = list(rows.filter(after).order_by('timestamp','source_line','pk')[:3])
        return Response({'results':[{'id':str(m.pk),'text':m.text,'sender':m.sender,'timestamp':m.timestamp,'chat_id':str(m.chat_id),'chat__name':focus.chat.name,'is_focus':m.pk==focus.pk} for m in list(reversed(previous))+[focus]+following]})
