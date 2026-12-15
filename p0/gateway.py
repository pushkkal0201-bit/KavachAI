"""Limited text-only chat completion proxy; observation is not enforcement."""
import os
import secrets
import time
import uuid
from typing import Literal
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    model_config = ConfigDict(extra='forbid')
    role: Literal['system', 'developer', 'user', 'assistant']
    content: str = Field(min_length=1, max_length=4096)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    model: str = Field(min_length=1, max_length=128)
    messages: list[Message] = Field(min_length=1, max_length=16)
    stream: Literal[False] = False
    max_tokens: int = Field(default=256, ge=1, le=512)


class Gateway:
    transport = None  # Injectable transport for offline integration tests.

    def __init__(self, classifier):
        self.classifier = classifier
        self.url = os.getenv('KAVACH_UPSTREAM_URL', '')
        self.model = os.getenv('KAVACH_UPSTREAM_MODEL', '')
        self.key = os.getenv('KAVACH_GATEWAY_KEY', '')
        self.mode = os.getenv('KAVACH_GATEWAY_MODE', 'enforce')
        self.upstream_key = os.getenv('KAVACH_UPSTREAM_KEY', '')

    def authorize(self, authorization):
        try:
            url = urlsplit(self.url)
            valid_url = (url.scheme == 'https' or (url.scheme == 'http' and url.hostname in {'localhost', '127.0.0.1', '::1'})) and bool(url.hostname) and not any((url.username, url.password, url.query, url.fragment)) and url.path.endswith('/v1/chat/completions')
            _ = url.port
        except ValueError:
            valid_url = False
        if not valid_url or not self.model or not self.key or self.mode not in {'enforce', 'observe'}:
            raise HTTPException(503, 'Gateway not configured')
        if not secrets.compare_digest((authorization or '').encode(), ('Bearer ' + self.key).encode()):
            raise HTTPException(401, 'Unauthorized', headers={'WWW-Authenticate':'Bearer'})

    def screen(self, text, stage):
        result = self.classifier.classify(text)
        decision = result.get('decision')
        if decision == 'ALLOW' and result.get('calibrated') is True:
            return decision
        if self.mode == 'observe' and decision == 'REVIEW' and result.get('reason') == 'Policy calibration required' and result.get('scores'):
            return decision
        raise HTTPException(403 if decision == 'BLOCK' else 409, {'stage':stage, 'decision':'BLOCK' if decision == 'BLOCK' else 'REVIEW'})

    def complete(self, body, authorization):
        self.authorize(authorization)
        if body.model != self.model:
            raise HTTPException(400, 'Model not configured')
        if sum(len(m.content) for m in body.messages) > 8192:
            raise HTTPException(422, 'Message budget exceeded')
        decisions = [self.screen(m.content, 'input') for m in body.messages]
        headers = {'Authorization': 'Bearer ' + self.upstream_key} if self.upstream_key else {}
        payload = body.model_dump()
        try:
            with httpx.Client(timeout=20, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                with client.stream('POST', self.url, json=payload, headers=headers) as response:
                    response.raise_for_status()
                    data = bytearray()
                    for chunk in response.iter_bytes(chunk_size=8192):
                        data.extend(chunk)
                        if len(data) > 262144:
                            raise ValueError('Upstream response too large')
            import json
            choices = json.loads(data)['choices']
            if len(choices) != 1:
                raise ValueError('Expected one choice')
            choice = choices[0]
            message = choice['message']
            content = message['content']
            finish = choice['finish_reason']
            if message['role'] != 'assistant' or message.get('tool_calls') or message.get('function_call') or message.get('refusal') or finish not in {'stop','length'} or not isinstance(content, str) or not 1 <= len(content) <= 4096:
                raise ValueError('Unsupported upstream output')
        except (httpx.HTTPError, ValueError, TypeError, KeyError, IndexError, AttributeError):
            raise HTTPException(502, 'Upstream response unavailable or unsupported') from None
        output = self.screen(content, 'output')
        return {'id':'chatcmpl-' + uuid.uuid4().hex, 'object':'chat.completion', 'created':int(time.time()), 'model':self.model, 'choices':[{'index':0, 'message':{'role':'assistant','content':content}, 'finish_reason':finish}]}, {'X-Kavach-Mode':self.mode, 'X-Kavach-Input-Decision':'REVIEW' if 'REVIEW' in decisions else 'ALLOW', 'X-Kavach-Output-Decision':output}
