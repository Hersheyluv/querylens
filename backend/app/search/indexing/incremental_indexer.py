"""
Incremental indexing: keep the ``InvertedIndex`` and ``AutocompleteTrie`` in
sync as documents are created, updated, and deleted, in time proportional
to the affected document's size -- not the whole corpus.

See docs/algorithms.md section 6 for the create/update/delete policy this
class implements.
"""
from __future__ import annotations

from app.search.indexing.inverted_index import InvertedIndex
from app.search.indexing.tokenizer import tokenize
from app.search.trie.autocomplete_trie import AutocompleteTrie


class IncrementalIndexer:
    """Wires document CRUD events to ``InvertedIndex`` mutations plus
    ``AutocompleteTrie`` sync.

    This class owns none of the SQLite ``documents`` table CRUD itself
    (that belongs to the route/document-repository layer per
    docs/architecture.md) -- it is handed a document's text and keeps the
    *index* (postings/vocabulary/doc_stats/corpus_stats + trie) consistent
    with it.
    """

    def __init__(self, index: InvertedIndex, trie: AutocompleteTrie) -> None:
        self._index = index
        self._trie = trie

    def on_document_created(self, doc_id: int, text: str) -> int:
        """Index a newly created document, syncing the trie for any term
        whose document_frequency just went 0 -> 1.

        Returns the document's token count (``|D|``), matching
        ``InvertedIndex.add_document``.
        """
        distinct_terms = set(tokenize(text))
        self._index.add_document(doc_id, text)
        for term in distinct_terms:
            self._trie.insert(term, self._index.document_frequency(term))
        return self._index.document_length(doc_id)

    def on_document_deleted(self, doc_id: int, text: str) -> None:
        """Remove a deleted document from the index, syncing the trie for
        any term whose document_frequency just dropped to 0.

        ``text`` must be the document's indexed text (its stored body at
        the time it was last (re)indexed) -- tokenization is deterministic,
        so re-tokenizing it here recovers the same term set that was
        indexed, without a separate reverse-lookup table.
        """
        distinct_terms = set(tokenize(text))
        self._index.remove_document(doc_id)
        for term in distinct_terms:
            if self._index.document_frequency(term) == 0:
                self._trie.delete(term)

    def on_document_updated(self, doc_id: int, old_text: str, new_text: str) -> int:
        """Re-index an updated document: delete-old then insert-new (per
        docs/algorithms.md section 6), reusing the create/delete paths.

        Returns the new token count.
        """
        self.on_document_deleted(doc_id, old_text)
        return self.on_document_created(doc_id, new_text)

    def rebuild_trie_from_vocabulary(self) -> AutocompleteTrie:
        """Replace this indexer's trie contents with a fresh rebuild from
        the ``InvertedIndex``'s current vocabulary (``terms`` table).

        Used after ``InvertedIndex.rebuild_from_db()``, which only
        rebuilds the SQLite-backed structures and leaves the in-memory
        trie to be rebuilt separately -- see docs/algorithms.md section 6,
        step 3.
        """
        self._trie = AutocompleteTrie()
        for term, document_frequency in self._index.vocabulary():
            self._trie.insert(term, document_frequency)
        return self._trie

    @property
    def trie(self) -> AutocompleteTrie:
        return self._trie
