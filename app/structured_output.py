"""Use the gateway's JSON schema support when available, retaining local validation."""
import json
import re


def model_json(response):
    choice = response['choices'][0]
    if choice.get('finish_reason') in ('length', 'content_filter'):
        raise ValueError('Unvollständige Modellantwort')
    return json.loads(re.sub(r'^`{3}(?:json)?\s*|\s*`{3}$', '', choice['message']['content'].strip()))


def record(properties):
    return {'type': 'object', 'properties': properties, 'required': list(properties),
            'additionalProperties': False}


def array(items):
    return {'type': 'array', 'items': items}


async def request(llm, messages, model, name, schema, **options):
    response_format = {'type': 'json_schema',
                       'json_schema': {'name': name, 'strict': True, 'schema': schema}}
    try:
        return await llm(messages, model, response_format=response_format, **options)
    except RuntimeError as error:
        if str(error) not in ('oMLX HTTP 400', 'oMLX HTTP 422'):
            raise
        # Older OpenAI-compatible servers may reject response_format. The caller
        # applies the same source and completeness checks to either response.
        return await llm(messages, model, **options)
