#include <linux/slab.h>
#include <linux/mutex.h>
#include "aicwf_debug.h"
#include "aicwf_txq_prealloc.h"

struct prealloc_txq{
    void *txq;
    size_t size;
    bool taken;
};

static struct prealloc_txq prealloc_txq;
static DEFINE_MUTEX(prealloc_txq_lock);
#define MAX_TXQ_SIZE 100 * 1024

/* The block is kept from one probe to the next, as one this large can be hard to get later. It serves one adapter at a
 * time: another one gets memory of its own. Give either back with aicwf_prealloc_txq_put(). */
void *aicwf_prealloc_txq_alloc(size_t size)
{
    void *txq;

    BUG_ON(size > MAX_TXQ_SIZE);

    mutex_lock(&prealloc_txq_lock);
    if (prealloc_txq.taken) {
        txq = kzalloc(size, GFP_KERNEL);
        goto out;
    }

    if (prealloc_txq.txq && prealloc_txq.size != size) {
        kfree(prealloc_txq.txq);
        prealloc_txq.txq = NULL;
    }
    if (!prealloc_txq.txq) {
        prealloc_txq.txq = kzalloc(size, GFP_KERNEL);
        prealloc_txq.size = size;
    } else {
        memset(prealloc_txq.txq, 0, size);
    }
    txq = prealloc_txq.txq;
    prealloc_txq.taken = txq != NULL;
out:
    mutex_unlock(&prealloc_txq_lock);
    if (!txq)
        AICWFDBG(LOGERROR, "%s txq kzalloc fail \r\n", __func__);
    return txq;
}

void aicwf_prealloc_txq_put(void *txq)
{
    if (!txq)
        return;
    mutex_lock(&prealloc_txq_lock);
    if (txq == prealloc_txq.txq)
        prealloc_txq.taken = false;
    else
        kfree(txq);
    mutex_unlock(&prealloc_txq_lock);
}

void aicwf_prealloc_txq_free(void)
{
    kfree(prealloc_txq.txq);
    prealloc_txq.txq = NULL;
}

EXPORT_SYMBOL(aicwf_prealloc_txq_alloc);
EXPORT_SYMBOL(aicwf_prealloc_txq_put);

