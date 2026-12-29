#ifndef __AICWF_TXQ_PREALLOC_H
#define __AICWF_TXQ_PREALLOC_H

void *aicwf_prealloc_txq_alloc(size_t size);
void aicwf_prealloc_txq_put(void *txq);
void aicwf_prealloc_txq_free(void);

#endif
