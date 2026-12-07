"""Explicitly opted-in bibliographic discovery. Metadata is not full-text evidence.
Only a fixed HTTPS provider is contacted; arbitrary URLs/redirects are never fetched.
API contract: https://www.crossref.org/documentation/retrieve-metadata/rest-api/
"""
import asyncio
import json
import re
import time
from urllib.parse import quote
import httpx
from app.core.errors import BackendError

_lock=asyncio.Lock()
_last_request=0.0

async def discover(payload, transport=None):
    global _last_request
    async with _lock:
        if time.monotonic()-_last_request<2:
            raise BackendError('discovery_rate_limit','Wait two seconds between external discovery requests.',429,True)
        _last_request=time.monotonic()
        try:
            async with httpx.AsyncClient(trust_env=False,follow_redirects=False,timeout=10,transport=transport,
                    headers={'User-Agent':'ChanakyaLocalResearch/0.12 (bibliographic discovery)','Accept':'application/json'}) as client:
                async with client.stream('GET','https://api.crossref.org/works',params={
                    'query.bibliographic':payload.query,'rows':payload.limit,'select':'DOI,title,publisher,published,type'}) as response:
                    if response.status_code!=200:raise BackendError('discovery_unavailable','Scholarly metadata provider unavailable or rate limited.',502,True)
                    data=bytearray()
                    async for chunk in response.aiter_bytes():
                        data.extend(chunk)
                        if len(data)>131072:raise BackendError('discovery_response_limit','Metadata response exceeded the size limit.',502)
            raw=json.loads(data);items=raw['message']['items']
            if not isinstance(items,list):raise ValueError('shape')
            result=[];seen=set()
            for item in items[:payload.limit]:
                doi=item.get('DOI','')
                if not isinstance(doi,str) or not re.fullmatch(r'10\.\d{4,9}/[^\s\x00-\x1f]{1,180}',doi) or doi.casefold() in seen:continue
                seen.add(doi.casefold())
                title=item.get('title',['Untitled'])
                title=title[0] if isinstance(title,list) and title and isinstance(title[0],str) else 'Untitled'
                result.append({'doi':doi,'title':title[:500],'publisher':str(item.get('publisher','Unknown'))[:200],
                    'url':'https://doi.org/'+quote(doi,safe='/'),'published':item.get('published'),
                    'source_authenticity_verified':False,'content_kind':'bibliographic_metadata'})
            return {'provider':'Crossref','query':payload.query,'items':result,
                    'notice':'Discovery metadata only. Open and obtain permitted full text, then upload it before using it as evidence. Metadata does not establish source credibility.'}
        except (httpx.HTTPError,ValueError,KeyError,TypeError) as error:
            raise BackendError('discovery_failed','External metadata could not be retrieved or parsed.',502,True) from error
