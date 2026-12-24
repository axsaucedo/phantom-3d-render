# Runs trees and operations in Godot and prints what happened, as JSON on stdout.
# Godot --headless --no-header --script tree.gd -- in.json
#
# In:  {"cases": [{"name", "frames", "tree": NODE, "ops": [[frame, OP], ...]}]}
# NODE {"id", "pos", "quat" (x y z w) or "turn" (degrees), "scale"} or {"id", "matrix" (12 numbers, rows)}, and "children", "on": {"enter|ready|process|exit": [OP, ...]}
#      What is in "on" runs once, inside the first such callback of that node.
# OP   {"op": "add", "to", "tree": NODE} or {"op": "add", "to", "node"} for one that is there already
#      {"op": "remove" | "free" | "queue_free", "node"}, {"op": "move", "node", "to", "keep"}, {"op": "set", "node", and what NODE has}
#      "deferred": true hands it to call_deferred.
# Out: {"cases": [{"name", "log": [...], "nodes": {id: {...}}, "order": [...]}]}
#      In the log: ["frame", n], ["enter", id], ... and {"op", "node", "deferred", "tag", "ok"}, tag as it was given: ok is false if the tree is not as asked right after the
#      call, null if the call broke off the script. What Godot says of it is on stderr, after a line "#case op".
extends SceneTree

class Item extends Node3D:
	var id: String
	var main: SceneTree
	var on := {}
	func _enter_tree(): main.hit("enter", self)
	func _ready(): main.hit("ready", self)
	func _process(_delta): main.hit("process", self)
	func _exit_tree(): main.hit("exit", self)

var cases: Array
var at := 0
var frame := 0
var out := []
var nodes := {}
var events := []

func _initialize():
	cases = JSON.parse_string(FileAccess.get_file_as_string(OS.get_cmdline_user_args()[0])).cases

# Godot calls this at the start of a frame, before the nodes' own _process.
func _process(_delta):
	if at == cases.size():
		print(JSON.stringify({"cases": out}, "", false, true))
		return true
	var c: Dictionary = cases[at]
	if frame == int(c.get("frames", 1)):
		finish(c)
		return false
	events.append(["frame", frame])
	if frame == 0:
		root.add_child(build(c.tree))
	for op in c.get("ops", []):
		if int(op[0]) == frame:
			run(op[1])
	frame += 1
	return false

func build(d: Dictionary) -> Item:
	var n := Item.new()
	n.id = d.id
	n.name = d.id
	n.main = self
	n.on = d.get("on", {}).duplicate()
	place(n, d)
	nodes[n.id] = n
	for c in d.get("children", []):
		n.add_child(build(c))
	return n

func place(n: Node3D, d: Dictionary):
	if d.has("matrix"):
		var m: Array = d.matrix
		n.transform = Transform3D(Vector3(m[0], m[4], m[8]), Vector3(m[1], m[5], m[9]), Vector3(m[2], m[6], m[10]), Vector3(m[3], m[7], m[11]))
	if d.has("pos"): n.position = Vector3(d.pos[0], d.pos[1], d.pos[2])
	if d.has("quat"): n.quaternion = Quaternion(d.quat[0], d.quat[1], d.quat[2], d.quat[3])
	if d.has("turn"): n.rotation_degrees = Vector3(d.turn[0], d.turn[1], d.turn[2])
	if d.has("scale"): n.scale = Vector3(d.scale[0], d.scale[1], d.scale[2])

func hit(what: String, n: Item):
	events.append([what, n.id])
	if n.on.has(what):
		var ops: Array = n.on[what]
		n.on.erase(what)
		for op in ops:
			if op.get("deferred", false): run.call_deferred(op)
			else: run(op)

func run(op: Dictionary):
	var e := {"op": op.op, "node": op.node if op.has("node") else op.tree.id, "deferred": op.get("deferred", false), "tag": op.get("tag"), "ok": null}
	events.append(e)
	printerr("#%s %d" % [cases[at].name, events.size() - 1])
	var n = nodes.get(e.node)
	match op.op:
		"add":
			if n == null: n = build(op.tree)
			nodes[op.to].add_child(n)
			e.ok = n.get_parent() == nodes[op.to]
		"remove":
			if n.get_parent(): n.get_parent().remove_child(n)
			e.ok = n.get_parent() == null
		"move":
			n.reparent(nodes[op.to], op.get("keep", true))
			if n.get_parent() == null: e.lost = true
			e.ok = n.get_parent() == nodes[op.to]
		"free":
			n.free()
			e.ok = not is_instance_valid(n)
		"queue_free":
			n.queue_free()
			e.ok = n.is_queued_for_deletion()
		"set":
			place(n, op)
			e.ok = true
	printerr("#")

func rows(t: Transform3D) -> Array:
	var b := t.basis
	return [b.x.x, b.y.x, b.z.x, t.origin.x, b.x.y, b.y.y, b.z.y, t.origin.y, b.x.z, b.y.z, b.z.z, t.origin.z]

func finish(c: Dictionary):
	var log := events
	events = []
	var found := {}
	for id in nodes:
		var n = nodes[id]
		if not is_instance_valid(n):
			found[id] = null
			continue
		var p = n.get_parent()
		found[id] = {"parent": p.id if p is Item else null, "inside": n.is_inside_tree(), "local": rows(n.transform), "global": rows(n.global_transform) if n.is_inside_tree() else null}
	var order := []
	for t in root.get_children(): walk(t, order)
	out.append({"name": c.name, "log": log, "nodes": found, "order": order})
	for id in nodes:
		if is_instance_valid(nodes[id]): nodes[id].on = {}
	for id in nodes:
		if is_instance_valid(nodes[id]): nodes[id].free()
	nodes = {}
	events = []
	frame = 0
	at += 1

func walk(n: Node, order: Array):
	if n is Item: order.append(n.id)
	for c in n.get_children(): walk(c, order)
