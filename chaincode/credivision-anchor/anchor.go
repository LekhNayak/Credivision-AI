package main

import (
	"encoding/json"
	"errors"
	"fmt"
	"math"
	"regexp"
	"time"

	"github.com/hyperledger/fabric-contract-api-go/v2/contractapi"
)

// Clients read these codes at the start of an error message. Messages never repeat the input,
// because rejected input could hold personal data.
var (
	errInvalid  = errors.New("INVALID_RECORD: the record does not match schema version 1")
	errConflict = errors.New("ANCHOR_CONFLICT: this event or sequence is already anchored with different content")
	errNotFound = errors.New("NOT_FOUND: no record has this event ID")
)

// sequenceIndex keeps one entry for each application and sequence number, in order.
const sequenceIndex = "application~seq"

var (
	uuidPattern = regexp.MustCompile(`^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$`)
	hashPattern = regexp.MustCompile(`^[0-9a-f]{64}$`)
	typePattern = regexp.MustCompile(`^[A-Z][A-Z_]{0,63}$`)
	fieldNames  = []string{
		"eventId", "appRef", "seq", "eventType", "eventHash", "prevHash", "occurredAt", "schemaVersion",
	}
)

const timeLayout = "2006-01-02T15:04:05.000Z"

// Record is everything that may go on-chain (SDD 12.4).
type Record struct {
	EventID       string `json:"eventId"`
	AppRef        string `json:"appRef"`
	Seq           int64  `json:"seq"`
	EventType     string `json:"eventType"`
	EventHash     string `json:"eventHash"`
	PrevHash      string `json:"prevHash"`
	OccurredAt    string `json:"occurredAt"`
	SchemaVersion int64  `json:"schemaVersion"`
}

// Anchor is a stored record with the transaction that first stored it.
type Anchor struct {
	Record Record `json:"record"`
	TxID   string `json:"txId"`
}

// AnchorContract has no update or delete function on purpose (SDD 12.5).
type AnchorContract struct {
	contractapi.Contract
}

// AnchorEvent stores a record once. Repeating it returns the first anchor.
func (c *AnchorContract) AnchorEvent(ctx contractapi.TransactionContextInterface, recordJSON string) (*Anchor, error) {
	record, err := parseRecord(recordJSON)
	if err != nil {
		return nil, err
	}
	existing, err := load(ctx, record.EventID)
	if err != nil {
		return nil, err
	}
	if existing != nil {
		if existing.Record != *record {
			return nil, errConflict
		}
		return existing, nil
	}
	stub := ctx.GetStub()
	// The padding makes text order match numeric order.
	index, err := stub.CreateCompositeKey(sequenceIndex, []string{record.AppRef, fmt.Sprintf("%010d", record.Seq)})
	if err != nil {
		return nil, err
	}
	// Without this check, a forged event with a new ID could take the place of an anchored one.
	taken, err := stub.GetState(index)
	if err != nil {
		return nil, err
	}
	if taken != nil {
		return nil, errConflict
	}
	anchor := &Anchor{Record: *record, TxID: stub.GetTxID()}
	body, err := json.Marshal(anchor)
	if err != nil {
		return nil, err
	}
	if err := stub.PutState(record.EventID, body); err != nil {
		return nil, err
	}
	return anchor, stub.PutState(index, []byte(record.EventID))
}

// GetAnchor returns one record.
func (c *AnchorContract) GetAnchor(ctx contractapi.TransactionContextInterface, eventID string) (*Record, error) {
	// Checked first, so an index key can never be read as if it were a record.
	if !uuidPattern.MatchString(eventID) {
		return nil, errNotFound
	}
	anchor, err := load(ctx, eventID)
	if err != nil {
		return nil, err
	}
	if anchor == nil {
		return nil, errNotFound
	}
	return &anchor.Record, nil
}

// ListByApplication returns the records of one application in sequence order.
func (c *AnchorContract) ListByApplication(ctx contractapi.TransactionContextInterface, appRef string) ([]*Record, error) {
	rows, err := ctx.GetStub().GetStateByPartialCompositeKey(sequenceIndex, []string{appRef})
	if err != nil {
		return nil, err
	}
	defer rows.Close()
	records := []*Record{}
	for rows.HasNext() {
		row, err := rows.Next()
		if err != nil {
			return nil, err
		}
		anchor, err := load(ctx, string(row.GetValue()))
		if err != nil {
			return nil, err
		}
		if anchor == nil {
			return nil, errNotFound
		}
		records = append(records, &anchor.Record)
	}
	return records, nil
}

func load(ctx contractapi.TransactionContextInterface, eventID string) (*Anchor, error) {
	body, err := ctx.GetStub().GetState(eventID)
	if err != nil || body == nil {
		return nil, err
	}
	anchor := new(Anchor)
	return anchor, json.Unmarshal(body, anchor)
}

func parseRecord(recordJSON string) (*Record, error) {
	// encoding/json accepts missing, unknown, null and differently cased names, so check them here.
	var fields map[string]json.RawMessage
	if json.Unmarshal([]byte(recordJSON), &fields) != nil || len(fields) != len(fieldNames) {
		return nil, errInvalid
	}
	for _, name := range fieldNames {
		if value, found := fields[name]; !found || string(value) == "null" {
			return nil, errInvalid
		}
	}
	record := new(Record)
	if json.Unmarshal([]byte(recordJSON), record) != nil {
		return nil, errInvalid
	}
	moment, err := time.Parse(timeLayout, record.OccurredAt)
	valid := err == nil && moment.Format(timeLayout) == record.OccurredAt &&
		uuidPattern.MatchString(record.EventID) &&
		hashPattern.MatchString(record.AppRef) &&
		hashPattern.MatchString(record.EventHash) &&
		hashPattern.MatchString(record.PrevHash) &&
		typePattern.MatchString(record.EventType) &&
		record.Seq >= 1 && record.Seq <= math.MaxInt32 &&
		record.SchemaVersion == 1
	if !valid {
		return nil, errInvalid
	}
	return record, nil
}
