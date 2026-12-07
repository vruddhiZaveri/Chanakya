import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {renderToStaticMarkup} from 'react-dom/server';
import {createElement} from 'react';
import {pathToFileURL} from 'node:url';
import {resolve} from 'node:path';
// Bundle project TSX for server rendering using Vite's existing esbuild dependency.
const output=resolve('.test-build/research-panels.mjs');
await build({entryPoints:['src/research-gap-panels.tsx'],outfile:output,bundle:true,platform:'node',format:'esm',packages:'external',logLevel:'silent'});
const {ResearchGapPanels,DecisionContext,SourceDiscovery}=await import(pathToFileURL(output));

test('adaptive panels distinguish model support, abstention, uncertainty and resource use',()=>{
 const result={investigation_plan:{profiles:[{name:'General',method:'Check exact evidence.'}],tasks:[],rubric:['scope']},
  support_assessments:[{alias:'E1',relation:'contradicts',quote:'Deployment is not approved.',rationale:'Explicit denial.',scope_limitation:'Pilot only.',status:'model_assessed'}],
  budget:{calls:5,accounted_tokens:750,input_tokens:500,output_tokens:250,telemetry_complete:true,retrievals:0,elapsed_seconds:3,limits:{calls:12,tokens:24000,seconds:480}},
  uncertainty:{abstained:true,reason:'Conflict unresolved.'},stop_reason:'call_budget_exhausted',control_actions:[],source_context:[],argument_revisions:[]};
 const html=renderToStaticMarkup(createElement(ResearchGapPanels,{result}));
 assert.match(html,/System abstained/);assert.match(html,/not independent verification/);assert.match(html,/contradicts/);assert.match(html,/5.*12/);assert.match(html,/No revision was requested/);
});

test('decision brief retains alternatives and revision conditions without hiding model synthesis',()=>{
 const html=renderToStaticMarkup(createElement(DecisionContext,{brief:{alternatives:['Pilot','Full deployment'],criteria:['Budget'],assumptions:[],supporting_evidence:['E1'],opposing_evidence:[],conditions_for_revision:'New policy required.',next_steps:['Human review'],model_proposed_recommendation:'Defer deployment.'}}));
 assert.match(html,/Full deployment/);assert.match(html,/New policy required/);assert.match(html,/before adoption checks/);assert.match(html,/Defer deployment/);
});

test('external metadata discovery starts disabled and discloses query transmission',()=>{
 const html=renderToStaticMarkup(createElement(SourceDiscovery,{sessionId:'test'}));
 assert.match(html,/Send this query to Crossref/);assert.match(html,/disabled=""/);assert.match(html,/Results are not evidence/);
});
