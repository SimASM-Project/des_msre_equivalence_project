"""R2-B2 Model A: merge line ML(B). Writes the three JSON specifications (EG, extended
ACD, DEVS) for B in {1, 2, 4} into eg/, acd/, devs/ next to this script.

One model, three translations (see SPEC_ML.md for the state mapping, the five
instant types and the stream draw order):

  arrivals -> Q1 -> S1 (batch of 2, one "service_1" draw per batch)
           -> route draw per entity ("route", u < 0.5 -> QA else QB)
           -> A | B (single servers, "service_A" / "service_B")
           -> Q3 (capacity B, waiting entities only; blocking after service at A, B)
           -> S3 ("service_3") -> departure

ACD release guard variants (--acd-guard):
  literal   build rule 8 as written: guard marking(Q3) < buffer_capacity.
  reserved  (default) guard marking(Q3) + reserved_3 < buffer_capacity, where the
            counter reserved_3 is incremented at the at-begin of ReleaseA/ReleaseB
            and decremented at their at-end. Needed because a zero-duration
            activity produces its tokens at its at-end, which runs in the time
            phase after the scan: with the literal guard both releases start in
            the same scan when one slot frees (diagnosed on ml_2, seed 42).

Usage: python ml_make_jsons.py [--acd-guard literal|reserved] [--out DIR]
"""
import argparse
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
SIZES = [1, 2, 4]

IAT_MEAN = 1.25
IST_MEAN = 1.0
BATCH_MEAN = 2.0
ROUTE_PROB = 0.5
T_END = 500.0


def params_common(B):
    return {
        "iat_mean": {"type": "Real", "value": IAT_MEAN, "description": "Inter-arrival time mean"},
        "ist_mean": {"type": "Real", "value": IST_MEAN, "description": "Service time mean at A, B, S3"},
        "batch_mean": {"type": "Real", "value": BATCH_MEAN, "description": "Service time mean per batch at S1"},
        "route_prob": {"type": "Real", "value": ROUTE_PROB, "description": "Probability that an entity is routed to A"},
        "buffer_capacity": {"type": "Nat", "value": B, "description": "Capacity of Q3 (waiting entities only)"},
        "sim_end_time": {"type": "Real", "value": T_END, "description": "Simulation end time"},
    }


# =============================================================================
# EVENT GRAPH
# =============================================================================

def eg_json(B):
    name = f"ml_{B}"
    sv = {
        "queue_count_1": {"type": "Nat", "initial": 0, "description": "Number waiting in Q1"},
        "server_count_1": {"type": "Nat", "initial": 0, "description": "S1 busy (0 or 1); a batch of 2 occupies it"},
        "queue_count_A": {"type": "Nat", "initial": 0, "description": "Number waiting in QA"},
        "server_count_A": {"type": "Nat", "initial": 0, "description": "A busy (0 or 1); a blocked server counts as busy"},
        "queue_count_B": {"type": "Nat", "initial": 0, "description": "Number waiting in QB"},
        "server_count_B": {"type": "Nat", "initial": 0, "description": "B busy (0 or 1); a blocked server counts as busy"},
        "queue_count_3": {"type": "Nat", "initial": 0, "description": "Number waiting in Q3 (capacity buffer_capacity)"},
        "server_count_3": {"type": "Nat", "initial": 0, "description": "S3 busy (0 or 1)"},
        "blocked_A": {"type": "Nat", "initial": 0, "description": "1 while A holds a finished entity because Q3 is full"},
        "blocked_B": {"type": "Nat", "initial": 0, "description": "1 while B holds a finished entity because Q3 is full"},
        "load_id_counter": {"type": "Nat", "initial": 0},
        "departure_count": {"type": "Nat", "initial": 0},
    }
    streams = {
        "interarrival_time": {"distribution": "exponential", "params": {"mean": "iat_mean"}, "stream_name": "arrivals"},
        "service_time_1": {"distribution": "exponential", "params": {"mean": "batch_mean"}, "stream_name": "service_1"},
        "route_decision": {"distribution": "uniform", "params": {"min": 0.0, "max": 1.0}, "stream_name": "route"},
        "service_time_A": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_A"},
        "service_time_B": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_B"},
        "service_time_3": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_3"},
    }

    def station(X, stream):
        """Start_X / Finish_X for the single servers A and B (blocking after service)."""
        return [
            {"name": f"Start_{X}",
             "description": f"Service start at {X}",
             "state_change": f"queue_count_{X} := queue_count_{X} - 1; server_count_{X} := 1"},
            {"name": f"Finish_{X}",
             "description": f"Service completion at {X}: move to Q3 if it has room (tested on the pre-state), else block",
             "let": ["room = queue_count_3 < buffer_capacity"],
             "conditional_changes": [
                 {"condition": "room", "state_change": f"server_count_{X} := 0; queue_count_3 := queue_count_3 + 1"},
                 {"condition": "not room", "state_change": f"blocked_{X} := 1"},
             ]},
        ]

    def unblock(X):
        return {"name": f"Unblock_{X}",
                "description": f"{X}'s held entity moves into the slot freed by Start_3; the vertex guard re-checks the room "
                               f"at execution time (build rule 1), so the second Unblock of the instant is a no-op",
                "guard": "queue_count_3 < buffer_capacity",
                "state_change": f"blocked_{X} := 0; server_count_{X} := 0; queue_count_3 := queue_count_3 + 1"}

    vertices = [
        {"name": "Arrive", "description": "Arrival into Q1",
         "state_change": "load_id_counter := load_id_counter + 1; queue_count_1 := queue_count_1 + 1"},
        {"name": "Start_1", "description": "Batch start at S1: takes two entities from Q1",
         "state_change": "queue_count_1 := queue_count_1 - 2; server_count_1 := 1"},
        {"name": "Finish_1",
         "description": "Batch completion at S1: route entity 1 then entity 2 (one 'route' draw each)",
         "state_change": "server_count_1 := 0",
         "let": ["u1 = route_decision", "u2 = route_decision"],
         "conditional_changes": [
             {"condition": "u1 < route_prob", "state_change": "queue_count_A := queue_count_A + 1"},
             {"condition": "u1 >= route_prob", "state_change": "queue_count_B := queue_count_B + 1"},
             {"condition": "u2 < route_prob", "state_change": "queue_count_A := queue_count_A + 1"},
             {"condition": "u2 >= route_prob", "state_change": "queue_count_B := queue_count_B + 1"},
         ]},
        *station("A", "service_time_A"),
        *station("B", "service_time_B"),
        {"name": "Start_3", "description": "Service start at S3: takes one entity from Q3 (frees exactly one slot)",
         "state_change": "queue_count_3 := queue_count_3 - 1; server_count_3 := 1"},
        unblock("A"),
        unblock("B"),
        {"name": "Finish_3", "description": "Service completion at S3: departure",
         "state_change": "server_count_3 := 0; departure_count := departure_count + 1"},
    ]

    def e(src, dst, delay=0, cond="true", prio=0, desc=None):
        d = {"from": src, "to": dst, "delay": delay, "condition": cond, "priority": prio}
        if desc:
            d["description"] = desc
        return d

    start_A = "queue_count_A > 0 and server_count_A == 0"
    start_B = "queue_count_B > 0 and server_count_B == 0"
    start_1 = "queue_count_1 >= 2 and server_count_1 == 0"
    start_3 = "queue_count_3 > 0 and server_count_3 == 0"
    edges = [
        e("Arrive", "Arrive", "interarrival_time"),
        e("Arrive", "Start_1", 0, start_1),
        e("Start_1", "Finish_1", "service_time_1"),
        e("Finish_1", "Start_A", 0, start_A),
        e("Finish_1", "Start_B", 0, start_B),
        e("Finish_1", "Start_1", 0, start_1, desc="Next batch if Q1 holds at least 2"),
        e("Start_A", "Finish_A", "service_time_A"),
        e("Finish_A", "Start_3", 0, start_3, desc="Edge condition reads the buffer count (S3 idle implies Q3 was empty)"),
        e("Finish_A", "Start_A", 0, start_A),
        e("Start_B", "Finish_B", "service_time_B"),
        e("Finish_B", "Start_3", 0, start_3),
        e("Finish_B", "Start_B", 0, start_B),
        e("Start_3", "Finish_3", "service_time_3"),
        e("Start_3", "Unblock_A", 0, "blocked_A == 1", 1, desc="Edge priority 1: A's held entity moves first"),
        e("Start_3", "Unblock_B", 0, "blocked_B == 1", 0, desc="Edge priority 0: B's held entity moves only if the slot is still free (vertex guard)"),
        e("Unblock_A", "Start_A", 0, start_A),
        e("Unblock_B", "Start_B", 0, start_B),
        e("Finish_3", "Start_3", 0, start_3),
    ]
    obs = {
        "queue_count_1": {"name": "queue_count_1", "expression": "queue_count_1", "description": "Number waiting in Q1"},
        "server_count_1": {"name": "server_count_1", "expression": "server_count_1", "description": "S1 busy"},
        "queue_count_A": {"name": "queue_count_A", "expression": "queue_count_A", "description": "Number waiting in QA"},
        "server_count_A": {"name": "server_count_A", "expression": "server_count_A", "description": "A busy (blocked counts as busy)"},
        "queue_count_B": {"name": "queue_count_B", "expression": "queue_count_B", "description": "Number waiting in QB"},
        "server_count_B": {"name": "server_count_B", "expression": "server_count_B", "description": "B busy (blocked counts as busy)"},
        "queue_count_3": {"name": "queue_count_3", "expression": "queue_count_3", "description": "Number waiting in Q3"},
        "server_count_3": {"name": "server_count_3", "expression": "server_count_3", "description": "S3 busy"},
        "blocked_A": {"name": "blocked_A", "expression": "blocked_A", "description": "A blocked"},
        "blocked_B": {"name": "blocked_B", "expression": "blocked_B", "description": "B blocked"},
        "departure_count": {"name": "departure_count", "expression": "departure_count", "description": "Total departures"},
    }
    return {
        "model_name": f"{name}_eg",
        "description": f"Merge line ML({B}) using Event Graph formalism - batch-of-2 station S1, coin-flip routing to A and B, "
                       f"shared buffer Q3 of capacity {B} with blocking after service, single server S3",
        "parameters": params_common(B),
        "state_variables": sv,
        "random_streams": streams,
        "vertices": vertices,
        "scheduling_edges": edges,
        "cancelling_edges": [],
        "initial_events": [{"event": "Arrive", "time": "interarrival_time"}],
        "stopping_condition": "sim_clocktime >= sim_end_time",
        "observables": obs,
        "statistics": [
            {"name": "throughput", "type": "count", "observable": "departure_count", "description": "Total departures"}],
    }


# =============================================================================
# EXTENDED ACTIVITY CYCLE DIAGRAM (schema_x dialect)
# =============================================================================

def acd_json(B, guard_mode="reserved"):
    name = f"ml_{B}"
    params = params_common(B)
    params["num_servers"] = {"type": "Nat", "value": 1, "description": "Servers per station (one each)"}

    def q(desc, n=0, tt="Job", res=False):
        return {"initial_tokens": n, "token_type": tt, "is_resource": res, "description": desc}

    queues = {
        "C": q("Creator resource queue", 1, "Resource", True),
        "Q1": q("Entities waiting in Q1 for a batch of 2"),
        "S1": q("S1 server resource", 1, "Resource", True),
        "RouteQ": q("Entities released by a batch, awaiting their route draw"),
        "QA": q("Entities waiting at A"),
        "SA": q("A server resource", 1, "Resource", True),
        "QB": q("Entities waiting at B"),
        "SB": q("B server resource", 1, "Resource", True),
        "Q3": q(f"Shared buffer in front of S3, capacity {B} (waiting entities only)"),
        "S3": q("S3 server resource", 1, "Resource", True),
        "BlockedA": q("Finished entity held on A's server because Q3 is full"),
        "BlockedSA": q("A's server while blocked", 0, "Resource", True),
        "BlockedB": q("Finished entity held on B's server because Q3 is full"),
        "BlockedSB": q("B's server while blocked", 0, "Resource", True),
        "Jobs": q("Departed entities (sink)"),
    }

    room_expr = "marking(Q3) < buffer_capacity"
    if guard_mode == "reserved":
        release_guard = "marking(Q3) + reserved_3 < buffer_capacity"
        reserve_begin = ["reserved_3 := reserved_3 + 1"]
        reserve_end = ["reserved_3 := reserved_3 - 1"]
    else:
        release_guard = room_expr
        reserve_begin, reserve_end = [], []

    def serve(X, prio):
        return {
            "name": f"Serve_{X}", "priority": prio,
            "description": f"Service at {X}; at-end arcs test the room in Q3 on the pre-state (build rule 7)",
            "duration": f"duration_serve_{X}",
            "at_begin": {"condition": "true",
                         "consume": [{"queue": f"S{X}", "count": 1, "bind_as": "server_token"},
                                     {"queue": f"Q{X}", "count": 1, "bind_as": "job_token"}],
                         "actions": []},
            "at_end": [
                {"condition": "room", "let": [f"room = {room_expr}"],
                 "produce": [{"queue": "Q3", "count": 1, "token_source": "job_token"},
                             {"queue": f"S{X}", "count": 1, "token_source": "server_token"}],
                 "actions": []},
                {"condition": "not room", "let": [f"room = {room_expr}"],
                 "produce": [{"queue": f"Blocked{X}", "count": 1, "token_source": "job_token"},
                             {"queue": f"BlockedS{X}", "count": 1, "token_source": "server_token"}],
                 "actions": []},
            ],
        }

    def release(X, prio):
        return {
            "name": f"Release{X}", "priority": prio,
            "description": f"Zero-duration: {X}'s held entity enters Q3 and {X}'s server is freed; guard g = room in Q3 "
                           f"(a marking test on a queue that is not an input of the activity)",
            "duration": 0.0,
            "at_begin": {"condition": release_guard,
                         "consume": [{"queue": f"Blocked{X}", "count": 1, "bind_as": "job_token"},
                                     {"queue": f"BlockedS{X}", "count": 1, "bind_as": "server_token"}],
                         "actions": list(reserve_begin)},
            "at_end": [
                {"condition": "true",
                 "produce": [{"queue": "Q3", "count": 1, "token_source": "job_token"},
                             {"queue": f"S{X}", "count": 1, "token_source": "server_token"}],
                 "actions": list(reserve_end)},
            ],
        }

    activities = [
        release("A", 0),
        release("B", 1),
        {
            "name": "Serve_3", "priority": 2, "description": "Service at S3; its start frees exactly one slot of Q3",
            "duration": "duration_serve_3",
            "at_begin": {"condition": "true",
                         "consume": [{"queue": "S3", "count": 1, "bind_as": "server_token"},
                                     {"queue": "Q3", "count": 1, "bind_as": "job_token"}],
                         "actions": []},
            "at_end": [{"condition": "true",
                        "produce": [{"queue": "S3", "count": 1, "token_source": "server_token"},
                                    {"queue": "Jobs", "count": 1, "token_source": "job_token"}],
                        "actions": ["departure_count := departure_count + 1"]}],
        },
        serve("A", 3),
        serve("B", 4),
        {
            "name": "Route", "priority": 5,
            "description": "Zero-duration: one 'route' draw per entity, bound once per firing; arcs by the draw",
            "duration": 0.0,
            "at_begin": {"condition": "true",
                         "consume": [{"queue": "RouteQ", "count": 1, "bind_as": "job_token"}],
                         "actions": []},
            "at_end": [
                {"condition": "u < route_prob", "let": ["u = route_decision"],
                 "produce": [{"queue": "QA", "count": 1, "token_source": "job_token"}], "actions": []},
                {"condition": "u >= route_prob", "let": ["u = route_decision"],
                 "produce": [{"queue": "QB", "count": 1, "token_source": "job_token"}], "actions": []},
            ],
        },
        {
            "name": "Serve_1", "priority": 6,
            "description": "Batch service at S1: W- = 2 from Q1, W+ = 2 to RouteQ (arc multiplicity)",
            "duration": "duration_serve_1",
            "at_begin": {"condition": "true",
                         "consume": [{"queue": "S1", "count": 1, "bind_as": "server_token"},
                                     {"queue": "Q1", "count": 2, "bind_as": "job_token"}],
                         "actions": []},
            "at_end": [{"condition": "true",
                        "produce": [{"queue": "S1", "count": 1, "token_source": "server_token"},
                                    {"queue": "RouteQ", "count": 2, "token_source": "job_token"}],
                        "actions": []}],
        },
        {
            "name": "Create", "priority": 7, "description": "Arrival generation",
            "duration": "duration_create",
            "at_begin": {"condition": "true",
                         "consume": [{"queue": "C", "count": 1, "bind_as": "creator_token"}],
                         "actions": []},
            "at_end": [{"condition": "true",
                        "produce": [{"queue": "C", "count": 1, "token_source": "creator_token"},
                                    {"queue": "Q1", "count": 1, "token_source": "new"}],
                        "actions": ["job_id_counter := job_id_counter + 1"]}],
        },
    ]
    streams = {
        "duration_create": {"distribution": "exponential", "params": {"mean": "iat_mean"}, "stream_name": "arrivals"},
        "duration_serve_1": {"distribution": "exponential", "params": {"mean": "batch_mean"}, "stream_name": "service_1"},
        "route_decision": {"distribution": "uniform", "params": {"low": 0.0, "high": 1.0}, "stream_name": "route"},
        "duration_serve_A": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_A"},
        "duration_serve_B": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_B"},
        "duration_serve_3": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_3"},
    }
    state_vars = {"job_id_counter": {"type": "Nat", "initial": 0},
                  "departure_count": {"type": "Nat", "initial": 0}}
    if guard_mode == "reserved":
        state_vars["reserved_3"] = {"type": "Nat", "initial": 0}
    obs = {
        "queue_count_1": {"name": "queue_count_1", "expression": "marking(Q1)", "description": "Number waiting in Q1"},
        "server_count_1": {"name": "server_count_1", "expression": "num_servers - marking(S1)", "description": "S1 busy"},
        "queue_count_A": {"name": "queue_count_A", "expression": "marking(QA)", "description": "Number waiting in QA"},
        "server_count_A": {"name": "server_count_A", "expression": "num_servers - marking(SA)", "description": "A busy (blocked counts as busy)"},
        "queue_count_B": {"name": "queue_count_B", "expression": "marking(QB)", "description": "Number waiting in QB"},
        "server_count_B": {"name": "server_count_B", "expression": "num_servers - marking(SB)", "description": "B busy (blocked counts as busy)"},
        "queue_count_3": {"name": "queue_count_3", "expression": "marking(Q3)", "description": "Number waiting in Q3"},
        "server_count_3": {"name": "server_count_3", "expression": "num_servers - marking(S3)", "description": "S3 busy"},
        "blocked_count_A": {"name": "blocked_count_A", "expression": "marking(BlockedA)", "description": "A blocked"},
        "blocked_count_B": {"name": "blocked_count_B", "expression": "marking(BlockedB)", "description": "B blocked"},
    }
    return {
        "model_name": f"{name}_acd",
        "description": f"Merge line ML({B}) using Activity Cycle Diagram - batch-of-2 station S1 (multiplicity 2), coin-flip "
                       f"routing to A and B, shared buffer Q3 of capacity {B} with blocking after service, single server S3",
        "parameters": params,
        "token_types": {
            "Job": {"name": "Job", "parent": "Token", "attributes": {}, "description": "Entity token"},
            "Resource": {"name": "Resource", "parent": "Token", "attributes": {}, "description": "Reusable resource token"},
        },
        "queues": queues,
        "activities": activities,
        "random_streams": streams,
        "state_variables": state_vars,
        "stopping_condition": "sim_clocktime >= sim_end_time",
        "observables": obs,
        "statistics": [{"name": "throughput", "type": "count", "expression": "departure_count", "description": "Total departures"}],
    }


# =============================================================================
# DEVS
# =============================================================================

def devs_json(B):
    name = f"ml_{B}"
    params = params_common(B)      # no service_capacity parameter: every server has capacity 1
    streams = {
        "interarrival_time": {"distribution": "exponential", "params": {"mean": "iat_mean"}, "stream_name": "arrivals"},
        "service_time_1": {"distribution": "exponential", "params": {"mean": "batch_mean"}, "stream_name": "service_1"},
        "route_decision": {"distribution": "uniform", "params": {"a": 0.0, "b": 1.0}, "stream_name": "route"},
        "service_time_A": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_A"},
        "service_time_B": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_B"},
        "service_time_3": {"distribution": "exponential", "params": {"mean": "ist_mean"}, "stream_name": "service_3"},
    }

    generator = {
        "name": "Generator", "description": "Arrival generator (source)",
        "inputs": [], "outputs": ["out"],
        "states": [{"name": "active", "time_advance": "interarrival_time"}],
        "initial_state": "active",
        "state_variables": {"job_count": {"type": "Nat", "initial": 0}},
        "internal_transitions": [{"from": "active", "to": "active", "state_change": "job_count := job_count + 1"}],
        "external_transitions": [],
        "output_function": [{"state": "active", "output_port": "out", "value": "job"}],
    }

    s1 = {
        "name": "S1",
        "description": "Batch-of-2 single server. busy -> rel_1 -> rel_2: one 'route' draw per release step, entity 1 then "
                       "entity 2, each released on to_A or to_B by its own draw (build rule 10)",
        "inputs": ["in"], "outputs": ["to_A", "to_B"],
        "states": [{"name": "idle", "time_advance": "infinity"},
                   {"name": "busy", "time_advance": "service_time_1"},
                   {"name": "rel_1", "time_advance": 0},
                   {"name": "rel_2", "time_advance": 0}],
        "initial_state": "idle",
        "state_variables": {"queue_len": {"type": "Nat", "initial": 0},
                            "busy_cnt": {"type": "Nat", "initial": 0},
                            "route_u": {"type": "Real", "initial": 0.0}},
        "internal_transitions": [
            {"from": "busy", "to": "rel_1", "state_change": "route_u := route_decision"},
            {"from": "rel_1", "to": "rel_2", "state_change": "route_u := route_decision"},
            {"from": "rel_2", "to": "idle", "condition": "queue_len < 2", "state_change": "busy_cnt := 0"},
            {"from": "rel_2", "to": "busy", "condition": "queue_len >= 2", "state_change": "queue_len := queue_len - 2"},
        ],
        "external_transitions": [
            {"from": "idle", "input_port": "in", "to": "idle", "condition": "queue_len == 0",
             "state_change": "queue_len := queue_len + 1"},
            {"from": "idle", "input_port": "in", "to": "busy", "condition": "queue_len >= 1",
             "state_change": "queue_len := queue_len - 1; busy_cnt := 1"},
            {"from": "busy", "input_port": "in", "to": "busy", "state_change": "queue_len := queue_len + 1"},
            {"from": "rel_1", "input_port": "in", "to": "rel_1", "state_change": "queue_len := queue_len + 1"},
            {"from": "rel_2", "input_port": "in", "to": "rel_2", "state_change": "queue_len := queue_len + 1"},
        ],
        "output_function": [
            {"state": "rel_1", "output_port": "to_A", "value": "job", "condition": "route_u < route_prob"},
            {"state": "rel_1", "output_port": "to_B", "value": "job", "condition": "route_u >= route_prob"},
            {"state": "rel_2", "output_port": "to_A", "value": "job", "condition": "route_u < route_prob"},
            {"state": "rel_2", "output_port": "to_B", "value": "job", "condition": "route_u >= route_prob"},
        ],
    }

    def feeder(X, stream):
        return {
            "name": X,
            "description": f"Single server {X} with blocking after service: on completion it sends the entity to S3 and "
                           f"waits in phase 'waiting' (the blocked phase) until S3 answers on 'release' (ack in the same "
                           f"instant if Q3 had room, slot message later otherwise)",
            "inputs": ["in", "release"], "outputs": ["out"],
            "states": [{"name": "idle", "time_advance": "infinity"},
                       {"name": "busy", "time_advance": stream},
                       {"name": "waiting", "time_advance": "infinity"}],
            "initial_state": "idle",
            "state_variables": {"queue_len": {"type": "Nat", "initial": 0},
                                "busy_cnt": {"type": "Nat", "initial": 0},
                                "blocked_flag": {"type": "Nat", "initial": 0}},
            "internal_transitions": [
                {"from": "busy", "to": "waiting", "state_change": "blocked_flag := 1"},
            ],
            "external_transitions": [
                {"from": "idle", "input_port": "in", "to": "busy", "state_change": "busy_cnt := 1"},
                {"from": "busy", "input_port": "in", "to": "busy", "state_change": "queue_len := queue_len + 1"},
                {"from": "waiting", "input_port": "in", "to": "waiting", "state_change": "queue_len := queue_len + 1"},
                {"from": "waiting", "input_port": "release", "to": "busy", "condition": "queue_len > 0",
                 "state_change": "queue_len := queue_len - 1; blocked_flag := 0"},
                {"from": "waiting", "input_port": "release", "to": "idle", "condition": "queue_len == 0",
                 "state_change": "busy_cnt := 0; blocked_flag := 0"},
            ],
            "output_function": [{"state": "busy", "output_port": "out", "value": "job"}],
        }

    s3 = {
        "name": "S3",
        "description": "Single server S3 owning the buffer Q3 (queue_len, capacity buffer_capacity, waiting entities only). "
                       "Accepts on in_A / in_B when there is room (ack in phase 'reply'), else records held_A / held_B. "
                       "On completion: 'out' to the sink (phase 'freeing'), then the next start frees one slot and "
                       "addresses it to A (slot_A) if held_A else to B (slot_B). The remaining service time is kept in "
                       "finish_time across the zero-time reply phase",
        "inputs": ["in_A", "in_B"], "outputs": ["out", "ack_A", "ack_B", "slot_A", "slot_B"],
        "states": [{"name": "idle", "time_advance": "infinity"},
                   {"name": "busy", "time_advance": "(S3_finish_time - sim_clocktime)"},
                   {"name": "reply", "time_advance": 0},
                   {"name": "freeing", "time_advance": 0}],
        "initial_state": "idle",
        "state_variables": {"queue_len": {"type": "Nat", "initial": 0},
                            "serving": {"type": "Nat", "initial": 0},
                            "held_A": {"type": "Nat", "initial": 0},
                            "held_B": {"type": "Nat", "initial": 0},
                            "reply_to": {"type": "Nat", "initial": 0},
                            "finish_time": {"type": "Real", "initial": 0.0}},
        "internal_transitions": [
            {"from": "reply", "to": "busy"},
            {"from": "busy", "to": "freeing"},
            {"from": "freeing", "to": "idle", "condition": "queue_len == 0", "state_change": "serving := 0"},
            {"from": "freeing", "to": "busy", "condition": "queue_len > 0 and held_A == 1",
             "state_change": "held_A := 0; finish_time := sim_clocktime + service_time_3"},
            {"from": "freeing", "to": "busy", "condition": "queue_len > 0 and held_A == 0 and held_B == 1",
             "state_change": "held_B := 0; finish_time := sim_clocktime + service_time_3"},
            {"from": "freeing", "to": "busy", "condition": "queue_len > 0 and held_A == 0 and held_B == 0",
             "state_change": "queue_len := queue_len - 1; finish_time := sim_clocktime + service_time_3"},
        ],
        "external_transitions": [
            {"from": "idle", "input_port": "in_A", "to": "reply",
             "state_change": "serving := 1; finish_time := sim_clocktime + service_time_3; reply_to := 1"},
            {"from": "idle", "input_port": "in_B", "to": "reply",
             "state_change": "serving := 1; finish_time := sim_clocktime + service_time_3; reply_to := 2"},
            {"from": "busy", "input_port": "in_A", "to": "reply", "condition": "queue_len < buffer_capacity",
             "state_change": "queue_len := queue_len + 1; reply_to := 1"},
            {"from": "busy", "input_port": "in_A", "to": "busy", "condition": "queue_len >= buffer_capacity",
             "state_change": "held_A := 1"},
            {"from": "busy", "input_port": "in_B", "to": "reply", "condition": "queue_len < buffer_capacity",
             "state_change": "queue_len := queue_len + 1; reply_to := 2"},
            {"from": "busy", "input_port": "in_B", "to": "busy", "condition": "queue_len >= buffer_capacity",
             "state_change": "held_B := 1"},
        ],
        "output_function": [
            {"state": "reply", "output_port": "ack_A", "value": "job", "condition": "reply_to == 1"},
            {"state": "reply", "output_port": "ack_B", "value": "job", "condition": "reply_to == 2"},
            {"state": "busy", "output_port": "out", "value": "job"},
            {"state": "freeing", "output_port": "slot_A", "value": "job", "condition": "held_A == 1"},
            {"state": "freeing", "output_port": "slot_B", "value": "job", "condition": "held_A == 0 and held_B == 1"},
        ],
    }

    sink = {
        "name": "Sink", "description": "Departure sink",
        "inputs": ["in"], "outputs": [],
        "states": [{"name": "idle", "time_advance": "infinity"}],
        "initial_state": "idle",
        "state_variables": {"departure_count": {"type": "Nat", "initial": 0}},
        "internal_transitions": [],
        "external_transitions": [{"from": "idle", "input_port": "in", "to": "idle",
                                  "state_change": "departure_count := departure_count + 1"}],
        "output_function": [],
    }

    def c(fm, fp, tm, tp):
        return {"from_model": fm, "from_port": fp, "to_model": tm, "to_port": tp}

    couplings = [
        c("Generator", "out", "S1", "in"),
        c("S1", "to_A", "A", "in"),
        c("S1", "to_B", "B", "in"),
        c("A", "out", "S3", "in_A"),
        c("B", "out", "S3", "in_B"),
        c("S3", "out", "Sink", "in"),
        c("S3", "ack_A", "A", "release"),
        c("S3", "ack_B", "B", "release"),
        c("S3", "slot_A", "A", "release"),
        c("S3", "slot_B", "B", "release"),
    ]
    obs = {
        "queue_count_1": {"name": "queue_count_1", "expression": "S1.queue_len", "description": "Number waiting in Q1"},
        "server_count_1": {"name": "server_count_1", "expression": "S1.busy_cnt", "description": "S1 busy"},
        "queue_count_A": {"name": "queue_count_A", "expression": "A.queue_len", "description": "Number waiting in QA"},
        "server_count_A": {"name": "server_count_A", "expression": "A.busy_cnt", "description": "A busy (blocked counts as busy)"},
        "queue_count_B": {"name": "queue_count_B", "expression": "B.queue_len", "description": "Number waiting in QB"},
        "server_count_B": {"name": "server_count_B", "expression": "B.busy_cnt", "description": "B busy (blocked counts as busy)"},
        "queue_count_3": {"name": "queue_count_3", "expression": "S3.queue_len", "description": "Number waiting in Q3"},
        "server_count_3": {"name": "server_count_3", "expression": "S3.serving", "description": "S3 busy"},
        "blocked_A": {"name": "blocked_A", "expression": "A.blocked_flag", "description": "A in its blocked phase"},
        "blocked_B": {"name": "blocked_B", "expression": "B.blocked_flag", "description": "B in its blocked phase"},
        "departure_count": {"name": "departure_count", "expression": "Sink.departure_count", "description": "Total departures"},
    }
    return {
        "model_name": f"{name}_devs",
        "description": f"Merge line ML({B}) using DEVS formalism - batch-of-2 S1 routing its own entities, feeders A and B "
                       f"with a blocked phase, S3 owning the buffer of capacity {B} and addressing the freed slot",
        "parameters": params,
        "random_streams": streams,
        "atomic_models": [generator, s1, feeder("A", "service_time_A"), feeder("B", "service_time_B"), s3, sink],
        "coupled_model": {
            "name": "MergeLine",
            "components": ["Generator", "S1", "A", "B", "S3", "Sink"],
            "internal_couplings": couplings,
            "external_input_couplings": [],
            "external_output_couplings": [],
            "select_priority": ["Generator", "S1", "A", "B", "S3", "Sink"],
        },
        "state_variables": {},
        "observables": obs,
        "statistics": [{"name": "throughput", "type": "count", "expression": "Sink.departure_count",
                        "description": "Total departures"}],
        "stopping_condition": "sim_clocktime >= sim_end_time",
    }


def write(out_dir, guard_mode):
    out_dir = Path(out_dir)
    written = []
    for B in SIZES:
        for f, make in (("eg", lambda b: eg_json(b)),
                        ("acd", lambda b: acd_json(b, guard_mode)),
                        ("devs", lambda b: devs_json(b))):
            p = out_dir / f / f"ml_B{B}_{f}.json"
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(json.dumps(make(B), indent=2) + "\n", encoding="utf-8", newline="\n")
            written.append(p)
    return written


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--acd-guard", default="reserved", choices=["literal", "reserved"])
    ap.add_argument("--out", default=str(HERE))
    a = ap.parse_args()
    for p in write(a.out, a.acd_guard):
        print("wrote", p)


if __name__ == "__main__":
    main()
