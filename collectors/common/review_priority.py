"""Rank raw discovery for investigation without deleting records or asserting lifecycle."""
import re
from .relevance import assess,norm

def priority(row):
    title=row.get('title_original') or row.get('title') or ''
    description=row.get('description') or row.get('description_original') or ''
    verdict=assess(title,description);t=norm(title);buyer=norm(row.get('buyer'))
    if verdict['verdict']=='relevant':
        return {'priority':'p1_explicit_scope','reason':verdict['reason'],'scope':verdict['verdict']}
    if verdict['verdict']=='needs_documents':
        return {'priority':'p2_specification_review','reason':verdict['reason'],'scope':verdict['verdict']}
    if row.get('source_id')=='mx_sidof':
        if re.search(r'\b(?:comision federal de electricidad|cfe)\b',t+' '+buyer):
            return {'priority':'p2_specification_review','reason':'CFE publication: inspect original procurement body','scope':verdict['verdict']}
        if re.search(r'^(?:acuerdo|decreto|resolucion|tipo de cambio|tasas? de interes|calendario|convenio de coordinacion)\b',t):
            return {'priority':'p4_nonprocurement_title','reason':'Gazette administrative or regulatory title; retain for audit','scope':verdict['verdict']}
    return {'priority':'p3_unresolved','reason':verdict['reason'],'scope':verdict['verdict']}

def rank(row):
    return (row.get('priority') or priority(row)['priority'],row.get('source_id') or '',row.get('record_id') or '')
