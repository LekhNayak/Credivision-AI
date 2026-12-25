package main

import (
	"encoding/json"
	"errors"
	"maps"
	"slices"
	"strings"
	"testing"

	"github.com/hyperledger/fabric-chaincode-go/v2/shim"
	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"
	"github.com/hyperledger/fabric-protos-go-apiv2/ledger/queryresult"
	"github.com/hyperledger/fabric-protos-go-apiv2/peer"
)

const (
	appRef  = "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa"
	eventA  = "0b8f6f0e-3c1a-4d53-9f5e-0a1b2c3d4e5f"
	eventB  = "1b8f6f0e-3c1a-4d53-9f5e-0a1b2c3d4e5f"
	goodDay = "2026-01-01T00:00:00.000Z"
)

// fakeStub is one peer's world state. Any call it does not define panics, so a new use of
// deletes, time or random data in the chaincode fails these tests.
type fakeStub struct {
	shim.ChaincodeStubInterface
	state map[string][]byte
	txID  string
	args  []string
}

func (s *fakeStub) GetTxID() string                     { return s.txID }
func (s *fakeStub) GetCreator() ([]byte, error)         { return nil, errors.New("not used") }
func (s *fakeStub) GetState(key string) ([]byte, error) { return s.state[key], nil }
func (s *fakeStub) PutState(key string, value []byte) error {
	s.state[key] = value
	return nil
}

func (s *fakeStub) GetFunctionAndParameters() (string, []string) { return s.args[0], s.args[1:] }

func (s *fakeStub) CreateCompositeKey(kind string, parts []string) (string, error) {
	return shim.CreateCompositeKey(kind, parts)
}

func (s *fakeStub) GetStateByPartialCompositeKey(kind string, parts []string) (shim.StateQueryIteratorInterface, error) {
	prefix, err := shim.CreateCompositeKey(kind, parts)
	if err != nil {
		return nil, err
	}
	found := &iterator{}
	for _, key := range slices.Sorted(maps.Keys(s.state)) {
		if strings.HasPrefix(key, prefix) {
			found.rows = append(found.rows, &queryresult.KV{Key: key, Value: s.state[key]})
		}
	}
	return found, nil
}

type iterator struct{ rows []*queryresult.KV }

func (i *iterator) HasNext() bool { return len(i.rows) > 0 }
func (i *iterator) Close() error  { return nil }
func (i *iterator) Next() (*queryresult.KV, error) {
	row := i.rows[0]
	i.rows = i.rows[1:]
	return row, nil
}

type peerNode struct {
	t         *testing.T
	stub      *fakeStub
	chaincode *contractapi.ContractChaincode
}

func newPeer(t *testing.T) *peerNode {
	t.Helper()
	chaincode, err := contractapi.NewChaincode(new(AnchorContract))
	if err != nil {
		t.Fatal(err)
	}
	return &peerNode{t, &fakeStub{state: map[string][]byte{}}, chaincode}
}

func (p *peerNode) call(txID string, args ...string) *peer.Response {
	p.stub.txID, p.stub.args = txID, args
	return p.chaincode.Invoke(p.stub)
}

func (p *peerNode) mustCall(txID string, args ...string) string {
	p.t.Helper()
	response := p.call(txID, args...)
	if response.GetStatus() != shim.OK {
		p.t.Fatalf("%s failed: %s", args[0], response.GetMessage())
	}
	return string(response.GetPayload())
}

func (p *peerNode) mustFail(code string, args ...string) {
	p.t.Helper()
	before := maps.Clone(p.stub.state)
	response := p.call("tx-fail", args...)
	if response.GetStatus() == shim.OK || !strings.HasPrefix(response.GetMessage(), code+":") {
		p.t.Fatalf("want %s, got %d %q", code, response.GetStatus(), response.GetMessage())
	}
	if !maps.EqualFunc(before, p.stub.state, slices.Equal) {
		p.t.Fatal("a refused call changed the ledger")
	}
}

// record returns a valid record as JSON with some fields changed. A nil value removes the field.
func record(changes map[string]any) string {
	fields := map[string]any{
		"eventId": eventA, "appRef": appRef, "seq": 2, "eventType": "DECISION_MADE",
		"eventHash": strings.Repeat("b", 64), "prevHash": strings.Repeat("c", 64),
		"occurredAt": goodDay, "schemaVersion": 1,
	}
	for key, value := range changes {
		if fields[key] = value; value == nil {
			delete(fields, key)
		}
	}
	body, err := json.Marshal(fields)
	if err != nil {
		panic(err)
	}
	return string(body)
}

func Test_section_12_5_a_record_is_stored_and_read_back(t *testing.T) {
	p := newPeer(t)
	var stored Anchor
	if err := json.Unmarshal([]byte(p.mustCall("tx-1", "AnchorEvent", record(nil))), &stored); err != nil {
		t.Fatal(err)
	}
	if stored.TxID != "tx-1" {
		t.Errorf("transaction = %q", stored.TxID)
	}
	want := `{"eventId":"` + eventA + `","appRef":"` + appRef + `","seq":2,"eventType":"DECISION_MADE",` +
		`"eventHash":"` + strings.Repeat("b", 64) + `","prevHash":"` + strings.Repeat("c", 64) + `",` +
		`"occurredAt":"` + goodDay + `","schemaVersion":1}`
	if got := p.mustCall("tx-2", "GetAnchor", eventA); got != want {
		t.Errorf("got  %s\nwant %s", got, want)
	}
}

func Test_section_12_5_repeating_identical_content_returns_the_first_anchor(t *testing.T) {
	p := newPeer(t)
	first := p.mustCall("tx-1", "AnchorEvent", record(nil))
	before := maps.Clone(p.stub.state)
	// The same content in another key order is still the same content.
	reordered := `{"schemaVersion":1,` + strings.TrimSuffix(strings.TrimPrefix(record(map[string]any{"schemaVersion": nil}), "{"), "}") + `}`
	for _, body := range []string{record(nil), reordered} {
		if again := p.mustCall("tx-2", "AnchorEvent", body); again != first {
			t.Errorf("got %s, want %s", again, first)
		}
	}
	if !maps.EqualFunc(before, p.stub.state, slices.Equal) {
		t.Error("a repeat changed the ledger")
	}
}

func Test_section_12_5_the_same_id_with_different_content_fails(t *testing.T) {
	for field, value := range map[string]any{
		"appRef": strings.Repeat("d", 64), "seq": 3, "eventType": "OFFER_ISSUED",
		"eventHash": strings.Repeat("d", 64), "prevHash": strings.Repeat("d", 64),
		"occurredAt": "2026-01-01T00:00:00.001Z",
	} {
		t.Run(field, func(t *testing.T) {
			p := newPeer(t)
			p.mustCall("tx-1", "AnchorEvent", record(nil))
			p.mustFail("ANCHOR_CONFLICT", "AnchorEvent", record(map[string]any{field: value}))
		})
	}
}

func Test_section_12_5_a_second_event_cannot_take_an_anchored_sequence(t *testing.T) {
	p := newPeer(t)
	p.mustCall("tx-1", "AnchorEvent", record(nil))
	p.mustFail("ANCHOR_CONFLICT", "AnchorEvent", record(map[string]any{"eventId": eventB}))
	p.mustCall("tx-2", "AnchorEvent", record(map[string]any{"eventId": eventB, "seq": 3}))
}

func Test_section_12_5_validation_is_strict(t *testing.T) {
	bad := map[string]string{
		"not JSON":          `{`,
		"not an object":     `[]`,
		"null":              `null`,
		"trailing data":     record(nil) + `{}`,
		"unknown field":     record(map[string]any{"fullName": "Asha Rao"}),
		"wrong case":        record(map[string]any{"eventId": nil, "EVENTID": eventA}),
		"null field":        strings.Replace(record(nil), `"seq":2`, `"seq":null`, 1),
		"upper-case event":  record(map[string]any{"eventId": strings.ToUpper(eventA)}),
		"event not a UUID":  record(map[string]any{"eventId": "event-1"}),
		"short app ref":     record(map[string]any{"appRef": strings.Repeat("a", 63)}),
		"upper-case hash":   record(map[string]any{"eventHash": strings.Repeat("B", 64)}),
		"long hash":         record(map[string]any{"prevHash": strings.Repeat("c", 65)}),
		"hash with newline": record(map[string]any{"prevHash": strings.Repeat("c", 64) + "\n"}),
		"zero seq":          record(map[string]any{"seq": 0}),
		"fractional seq":    record(map[string]any{"seq": 1.5}),
		"text seq":          record(map[string]any{"seq": "2"}),
		"huge seq":          record(map[string]any{"seq": 1 << 40}),
		"other schema":      record(map[string]any{"schemaVersion": 2}),
		"type with a name":  record(map[string]any{"eventType": "Asha Rao"}),
		"no milliseconds":   record(map[string]any{"occurredAt": "2026-01-01T00:00:00Z"}),
		"impossible date":   record(map[string]any{"occurredAt": "2026-02-30T00:00:00.000Z"}),
		"other time zone":   record(map[string]any{"occurredAt": "2026-01-01T00:00:00.000+05:30"}),
	}
	for _, field := range []string{
		"eventId", "appRef", "seq", "eventType", "eventHash", "prevHash", "occurredAt", "schemaVersion",
	} {
		bad["missing "+field] = record(map[string]any{field: nil})
	}
	for name, body := range bad {
		t.Run(name, func(t *testing.T) {
			p := newPeer(t)
			p.mustFail("INVALID_RECORD", "AnchorEvent", body)
			if message := p.call("tx", "AnchorEvent", body).GetMessage(); strings.Contains(message, "Asha") {
				t.Errorf("the message repeats rejected content: %q", message)
			}
		})
	}
}

func Test_section_12_5_a_missing_record_is_an_error(t *testing.T) {
	newPeer(t).mustFail("NOT_FOUND", "GetAnchor", eventA)
}

func Test_section_12_5_records_are_listed_by_application_in_sequence(t *testing.T) {
	p := newPeer(t)
	// 9 before 10 checks that the order is numeric, not alphabetical.
	for i, seq := range []int{10, 2, 100, 9} {
		id := strings.Replace(eventA, "0b8f", "0b8"+string(rune('0'+i)), 1)
		p.mustCall("tx", "AnchorEvent", record(map[string]any{"eventId": id, "seq": seq}))
	}
	p.mustCall("tx", "AnchorEvent", record(map[string]any{"eventId": eventB, "appRef": strings.Repeat("d", 64)}))
	var rows []Record
	if err := json.Unmarshal([]byte(p.mustCall("tx", "ListByApplication", appRef)), &rows); err != nil {
		t.Fatal(err)
	}
	var seqs []int64
	for _, row := range rows {
		seqs = append(seqs, row.Seq)
	}
	if !slices.Equal(seqs, []int64{2, 9, 10, 100}) {
		t.Errorf("sequences = %v", seqs)
	}
	if empty := p.mustCall("tx", "ListByApplication", strings.Repeat("e", 64)); empty != "[]" {
		t.Errorf("an unknown application returned %s", empty)
	}
}

func Test_section_12_5_there_is_no_update_or_delete_function(t *testing.T) {
	var metadata struct {
		Contracts map[string]struct {
			Transactions []struct{ Name string }
		}
	}
	body := newPeer(t).mustCall("tx", "org.hyperledger.fabric:GetMetadata")
	if err := json.Unmarshal([]byte(body), &metadata); err != nil {
		t.Fatal(err)
	}
	var names []string
	for _, transaction := range metadata.Contracts["AnchorContract"].Transactions {
		names = append(names, transaction.Name)
	}
	slices.Sort(names)
	if !slices.Equal(names, []string{"AnchorEvent", "GetAnchor", "ListByApplication"}) {
		t.Errorf("functions = %v", names)
	}
}
